"""Data retention service for purging expired events."""

from datetime import datetime, timedelta, timezone
from typing import Optional
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from backend.app.models import Child, Event


def run_retention(
    db: Session,
    retention_days: int = 90,
    parent_id: Optional[str] = None,
) -> int:
    """
    Delete events older than retention_days.

    When ``parent_id`` is provided, only deletes events belonging to children
    owned by that parent (preventing cross-tenant data deletion).

    Returns the number of deleted events.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)
    stmt = delete(Event).where(Event.ts < cutoff)
    if parent_id is not None:
        parent_children = select(Child.id).where(Child.parent_id == parent_id)
        stmt = stmt.where(Event.child_id.in_(parent_children))
    result = db.execute(stmt)
    db.commit()
    return result.rowcount or 0
