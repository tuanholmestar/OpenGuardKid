"""Local SQLite persistence for usage tracking, offline event outbox, and cached policy."""

from contextlib import contextmanager
import json
import os
import sqlite3
import threading
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional

from agent.config import get_config_path


def get_default_database_path() -> Path:
    """Return default SQLite path inside the agent config directory."""
    env_path = os.getenv("OPENGUARD_AGENT_DB", "").strip()
    if env_path:
        return Path(env_path)
    return get_config_path() / "openguard-agent.sqlite3"


DEFAULT_DATABASE_FILE = str(get_default_database_path())


class EventStore:
    """SQLite-backed store for telemetry events, daily screen-time usage, and cached policy."""

    def __init__(
        self,
        filename: Optional[str] = None,
        device_id: str = "device_001",
        child_id: str = "child_001",
    ):
        resolved_filename = str(filename) if filename else str(get_default_database_path())
        self.filename = resolved_filename
        self.device_id = device_id
        self.child_id = child_id
        directory = os.path.dirname(os.path.abspath(resolved_filename))
        os.makedirs(directory, exist_ok=True)
        self.connection = sqlite3.connect(resolved_filename)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA journal_mode=WAL;")
        self.connection.execute("PRAGMA busy_timeout=5000;")
        self._create_schema()

    def close(self) -> None:
        self.connection.close()

    @contextmanager
    def _connect(self, write: bool = False):
        conn = sqlite3.connect(self.filename)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=5000;")
        try:
            yield conn
        except Exception:
            conn.rollback()
            raise
        else:
            conn.commit()
        finally:
            conn.close()

    def _create_schema(self) -> None:
        with self.connection:
            self.connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    occurred_at TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    subject TEXT,
                    duration_sec INTEGER NOT NULL DEFAULT 0,
                    details_json TEXT NOT NULL DEFAULT '{}',
                    dedupe_key TEXT UNIQUE,
                    synced_at TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_events_unsynced
                    ON events(synced_at, id);
                CREATE TABLE IF NOT EXISTS daily_usage (
                    usage_date TEXT NOT NULL,
                    app_name TEXT NOT NULL,
                    duration_sec INTEGER NOT NULL,
                    PRIMARY KEY (usage_date, app_name)
                );
                CREATE TABLE IF NOT EXISTS active_policy (
                    singleton_id INTEGER PRIMARY KEY CHECK (singleton_id = 1),
                    policy_json TEXT NOT NULL,
                    policy_version INTEGER NOT NULL DEFAULT 0,
                    integrity_json TEXT NOT NULL DEFAULT '{}',
                    saved_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS agent_state (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )
            self._ensure_active_policy_columns()

    def _ensure_active_policy_columns(self) -> None:
        """Migrate legacy active_policy tables that lacked version/integrity columns."""
        columns = {
            row["name"]
            for row in self.connection.execute("PRAGMA table_info(active_policy)").fetchall()
        }
        if "policy_version" not in columns:
            self.connection.execute(
                "ALTER TABLE active_policy ADD COLUMN policy_version INTEGER NOT NULL DEFAULT 0"
            )
        if "integrity_json" not in columns:
            self.connection.execute(
                "ALTER TABLE active_policy ADD COLUMN integrity_json TEXT NOT NULL DEFAULT '{}'"
            )

    def log_event(
        self,
        event_type: str,
        occurred_at: datetime,
        subject: Optional[str] = None,
        duration_sec: int = 0,
        details: Optional[Dict[str, Any]] = None,
        dedupe_key: Optional[str] = None,
    ) -> bool:
        details_json = json.dumps(details or {}, ensure_ascii=False)
        with self._connect(write=True) as conn:
            cursor = conn.execute(
                """
                INSERT OR IGNORE INTO events
                    (occurred_at, event_type, subject, duration_sec,
                     details_json, dedupe_key)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    occurred_at.isoformat(),
                    event_type,
                    subject,
                    max(0, int(duration_sec)),
                    details_json,
                    dedupe_key,
                ),
            )
            return cursor.rowcount == 1

    def record_usage(
        self,
        usage_date: date,
        app_name: str,
        duration_sec: int,
        occurred_at: datetime,
    ) -> None:
        seconds = int(duration_sec)
        if seconds <= 0 or not app_name:
            return

        with self._connect(write=True) as conn:
            conn.execute(
                """
                INSERT INTO daily_usage (usage_date, app_name, duration_sec)
                VALUES (?, ?, ?)
                ON CONFLICT(usage_date, app_name)
                DO UPDATE SET duration_sec = duration_sec + excluded.duration_sec
                """,
                (usage_date.isoformat(), app_name, seconds),
            )
            conn.execute(
                """
                INSERT INTO events
                    (occurred_at, event_type, subject, duration_sec, details_json)
                VALUES (?, 'app_usage', ?, ?, '{}')
                """,
                (occurred_at.isoformat(), app_name, seconds),
            )

    def daily_usage_seconds(self, usage_date: date) -> int:
        with self._connect(write=False) as conn:
            row = conn.execute(
                """
                SELECT COALESCE(SUM(duration_sec), 0) AS total
                FROM daily_usage WHERE usage_date = ?
                """,
                (usage_date.isoformat(),),
            ).fetchone()
            return int(row["total"])

    def daily_usage_by_app(self, usage_date: date) -> Dict[str, int]:
        with self._connect(write=False) as conn:
            rows = conn.execute(
                """
                SELECT app_name, duration_sec
                FROM daily_usage
                WHERE usage_date = ?
                ORDER BY duration_sec DESC, app_name ASC
                """,
                (usage_date.isoformat(),),
            ).fetchall()
            return {row["app_name"]: int(row["duration_sec"]) for row in rows}

    def save_policy(
        self,
        policy: Dict[str, Any],
        saved_at: Optional[datetime] = None,
        policy_version: Optional[int] = None,
        integrity: Optional[Dict[str, Any]] = None,
    ) -> None:
        saved_at = saved_at or datetime.now(timezone.utc)
        version = (
            int(policy_version)
            if policy_version is not None
            else int(policy.get("version", 0) or 0)
        )
        integrity_json = json.dumps(integrity or {}, ensure_ascii=False)
        with self._connect(write=True) as conn:
            conn.execute(
                """
                INSERT INTO active_policy
                    (singleton_id, policy_json, policy_version, integrity_json, saved_at)
                VALUES (1, ?, ?, ?, ?)
                ON CONFLICT(singleton_id)
                DO UPDATE SET policy_json = excluded.policy_json,
                              policy_version = excluded.policy_version,
                              integrity_json = excluded.integrity_json,
                              saved_at = excluded.saved_at
                """,
                (
                    json.dumps(policy, ensure_ascii=False),
                    version,
                    integrity_json,
                    saved_at.isoformat(),
                ),
            )

    def load_policy(self) -> Optional[Dict[str, Any]]:
        with self._connect(write=False) as conn:
            row = conn.execute(
                "SELECT policy_json FROM active_policy WHERE singleton_id = 1"
            ).fetchone()
            return json.loads(row["policy_json"]) if row else None

    def load_policy_version(self) -> Optional[int]:
        with self._connect(write=False) as conn:
            row = conn.execute(
                "SELECT policy_version FROM active_policy WHERE singleton_id = 1"
            ).fetchone()
            return int(row["policy_version"]) if row and row["policy_version"] is not None else None

    def load_policy_record(self) -> Optional[Dict[str, Any]]:
        with self._connect(write=False) as conn:
            row = conn.execute(
                """
                SELECT policy_json, policy_version, integrity_json, saved_at
                FROM active_policy
                WHERE singleton_id = 1
                """
            ).fetchone()
            if not row:
                return None
            return {
                "policy": json.loads(row["policy_json"]),
                "policy_version": int(row["policy_version"]),
                "integrity": json.loads(row["integrity_json"] or "{}"),
                "saved_at": row["saved_at"],
            }

    def pending_events(self, limit: int = 100) -> List[Dict[str, Any]]:
        with self._connect(write=False) as conn:
            rows = conn.execute(
                """
                SELECT id, occurred_at, event_type, subject, duration_sec,
                       details_json
                FROM events
                WHERE synced_at IS NULL
                ORDER BY id
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            events = []
            for row in rows:
                event = {
                    "event_id": row["id"],
                    "ts": row["occurred_at"],
                    "device_id": self.device_id,
                    "child_id": self.child_id,
                    "type": row["event_type"],
                    "subject": row["subject"],
                    "duration_sec": row["duration_sec"],
                }
                event.update(json.loads(row["details_json"]))
                events.append(event)
            return events

    def mark_events_synced(
        self,
        event_ids: Iterable[int],
        synced_at: Optional[datetime] = None,
    ) -> None:
        id_list = list(event_ids)
        if not id_list:
            return
        synced_at = synced_at or datetime.now(timezone.utc)
        placeholders = ",".join("?" for _ in id_list)
        with self._connect(write=True) as conn:
            conn.execute(
                f"UPDATE events SET synced_at = ? WHERE id IN ({placeholders})",
                [synced_at.isoformat(), *id_list],
            )

    def prune_synced_events(
        self,
        older_than_days: int = 30,
        now: Optional[datetime] = None,
    ) -> int:
        """Delete already-synced events older than the retention window."""
        cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=older_than_days)
        with self._connect(write=True) as conn:
            cursor = conn.execute(
                """
                DELETE FROM events
                WHERE synced_at IS NOT NULL AND synced_at < ?
                """,
                (cutoff.isoformat(),),
            )
            return cursor.rowcount

    def clear_all_events(self) -> int:
        """Delete the local event outbox/cache without resetting quota usage."""
        with self._connect(write=True) as conn:
            event_cursor = conn.execute("DELETE FROM events")
            deleted_events = event_cursor.rowcount
            return int(deleted_events)

    def wipe_cached_events(self) -> int:
        """Delete ONLY cached local activity/domain/outbox events in the SQLite DB.

        Never touches pairing credentials, system files, active_policy, daily_usage,
        agent_state, or any file outside this SQLite database.
        """
        return self.clear_all_events()

    def get_state(self, key: str) -> Optional[str]:
        """Return a persisted key-value entry from `agent_state`, or None if absent."""
        clean_key = (key or "").strip()
        if not clean_key:
            return None
        with self._connect(write=False) as conn:
            row = conn.execute(
                "SELECT value FROM agent_state WHERE key = ?",
                (clean_key,),
            ).fetchone()
            return str(row["value"]) if row is not None else None

    def set_state(
        self,
        key: str,
        value: str,
        updated_at: Optional[datetime] = None,
    ) -> None:
        """Persist a key-value entry in `agent_state`."""
        clean_key = (key or "").strip()
        if not clean_key:
            raise ValueError("State key must be non-empty.")
        ts = (updated_at or datetime.now(timezone.utc)).isoformat()
        with self._connect(write=True) as conn:
            conn.execute(
                """
                INSERT INTO agent_state (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key)
                DO UPDATE SET value = excluded.value,
                              updated_at = excluded.updated_at
                """,
                (clean_key, str(value), ts),
            )

    def delete_state(self, key: str) -> bool:
        """Delete a key-value entry from `agent_state`. Returns True if deleted."""
        clean_key = (key or "").strip()
        if not clean_key:
            return False
        with self._connect(write=True) as conn:
            cursor = conn.execute(
                "DELETE FROM agent_state WHERE key = ?",
                (clean_key,),
            )
            return cursor.rowcount > 0

    def clear_active_policy(self) -> None:
        """Delete cached active policy record when enrolling/re-pairing a device."""
        with self._connect(write=True) as conn:
            conn.execute("DELETE FROM active_policy")
