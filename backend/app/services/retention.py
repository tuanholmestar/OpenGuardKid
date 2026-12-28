"""Data retention service and background scheduler for purging expired events."""

from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from backend.app.core.database import SessionLocal
from backend.app.models import Child, Event

logger = logging.getLogger(__name__)

DEFAULT_RETENTION_DAYS = 90
DEFAULT_RETENTION_INTERVAL_SECONDS = int(
    os.getenv("OGK_RETENTION_INTERVAL_SECONDS", "3600")
)
DEFAULT_RETENTION_BATCH_SIZE = 1000


def should_autostart_retention() -> bool:
    """Return True when the background retention scheduler should autostart.

    Controlled by ``OGK_RETENTION_AUTOSTART`` (default ``"auto"``):
    - ``"false"`` / ``"0"`` / ``"no"`` / ``"off"``: disabled.
    - ``"true"`` / ``"1"`` / ``"yes"`` / ``"on"``: enabled even under pytest.
    - ``"auto"`` (default): enabled unless ``PYTEST_CURRENT_TEST`` is set.
    """
    mode = os.getenv("OGK_RETENTION_AUTOSTART", "auto").strip().lower()
    if mode in ("false", "0", "no", "off"):
        return False
    if mode in ("true", "1", "yes", "on"):
        return True
    return not bool(os.getenv("PYTEST_CURRENT_TEST"))


def run_retention(
    db: Session,
    retention_days: int = DEFAULT_RETENTION_DAYS,
    parent_id: Optional[str] = None,
    batch_size: int = DEFAULT_RETENTION_BATCH_SIZE,
) -> int:
    """
    Delete events strictly older than ``retention_days`` UTC in batches.

    When ``parent_id`` is provided, only deletes events belonging to children
    owned by that parent (preventing cross-tenant data deletion).

    Returns the total number of deleted events.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)
    effective_batch = max(1, int(batch_size))
    total_deleted = 0

    while True:
        id_query = select(Event.id).where(Event.ts < cutoff)
        if parent_id is not None:
            parent_children = select(Child.id).where(Child.parent_id == parent_id)
            id_query = id_query.where(Event.child_id.in_(parent_children))
        batch_ids = db.execute(id_query.limit(effective_batch)).scalars().all()
        if not batch_ids:
            break

        result = db.execute(delete(Event).where(Event.id.in_(batch_ids)))
        db.commit()
        deleted_in_batch = int(result.rowcount or 0)
        total_deleted += deleted_in_batch
        if len(batch_ids) < effective_batch or deleted_in_batch == 0:
            break

    return total_deleted


class RetentionScheduler:
    """Async background scheduler for periodic 90-day event retention purges.

    Guarantees at-most-one concurrent purge via an ``asyncio.Lock``, catches
    transient errors without crashing the background loop, and exposes
    non-PII operational status for ``GET /admin/system-status``.
    """

    def __init__(
        self,
        session_factory: Callable[[], Session] = SessionLocal,
        retention_days: int = DEFAULT_RETENTION_DAYS,
        interval_seconds: int = DEFAULT_RETENTION_INTERVAL_SECONDS,
        batch_size: int = DEFAULT_RETENTION_BATCH_SIZE,
    ) -> None:
        self._session_factory = session_factory
        self.retention_days = retention_days
        self.interval_seconds = max(1, int(interval_seconds))
        self.batch_size = max(1, int(batch_size))

        self._lock: Optional[asyncio.Lock] = None
        self._stop_event: Optional[asyncio.Event] = None
        self._task: Optional[asyncio.Task[None]] = None
        self._last_run_at: Optional[datetime] = None
        self._last_deleted_count: int = 0
        self._last_error: Optional[str] = None

    def _ensure_primitives(self) -> tuple[asyncio.Lock, asyncio.Event]:
        if self._lock is None:
            self._lock = asyncio.Lock()
        if self._stop_event is None:
            self._stop_event = asyncio.Event()
        return self._lock, self._stop_event

    def _run_sync(self) -> int:
        db = self._session_factory()
        try:
            return run_retention(
                db,
                retention_days=self.retention_days,
                parent_id=None,
                batch_size=self.batch_size,
            )
        except Exception:
            try:
                db.rollback()
            except Exception:
                pass
            raise
        finally:
            db.close()

    async def run_once(self) -> int:
        """Execute one retention sweep. Skips immediately if another run holds the lock."""
        lock, _ = self._ensure_primitives()
        if lock.locked():
            logger.info("Retention sweep skipped because a previous run is still active")
            return 0

        async with lock:
            try:
                deleted = await asyncio.to_thread(self._run_sync)
                self._last_run_at = datetime.now(timezone.utc)
                self._last_deleted_count = int(deleted)
                self._last_error = None
                logger.info(
                    "Retention sweep completed: deleted=%d retention_days=%d at=%s",
                    self._last_deleted_count,
                    self.retention_days,
                    self._last_run_at.isoformat(),
                )
                return self._last_deleted_count
            except Exception as exc:
                self._last_error = type(exc).__name__
                logger.warning(
                    "Retention sweep failed with %s; will retry on next cycle",
                    type(exc).__name__,
                )
                return 0

    async def _loop(self) -> None:
        _, stop_event = self._ensure_primitives()
        # Immediate catch-up run on startup
        await self.run_once()
        while not stop_event.is_set():
            try:
                await asyncio.wait_for(
                    stop_event.wait(),
                    timeout=self.interval_seconds,
                )
            except asyncio.TimeoutError:
                await self.run_once()

    def start(self) -> None:
        """Start the background retention loop if not already running."""
        if self._task is not None and not self._task.done():
            return
        # Bind fresh asyncio primitives to the active running event loop
        self._lock = asyncio.Lock()
        self._stop_event = asyncio.Event()
        self._task = asyncio.create_task(self._loop(), name="ogk-retention-scheduler")

    async def stop(self) -> None:
        """Gracefully stop the background retention loop."""
        if self._stop_event is not None:
            self._stop_event.set()
        task = self._task
        self._task = None
        if task is not None:
            if not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
            else:
                try:
                    await task
                except asyncio.CancelledError:
                    pass
        self._lock = None
        self._stop_event = None

    def get_status(self) -> dict[str, Any]:
        """Return non-PII operational status for admin monitoring."""
        running = self._task is not None and not self._task.done()
        return {
            "running": running,
            "last_run_at": self._last_run_at.isoformat() if self._last_run_at else None,
            "last_deleted_count": self._last_deleted_count,
            "interval_seconds": self.interval_seconds,
            "retention_days": self.retention_days,
            "last_error": self._last_error,
        }


retention_scheduler = RetentionScheduler()
