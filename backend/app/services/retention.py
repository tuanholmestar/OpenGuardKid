"""Data retention service for purging expired events."""

from datetime import datetime, timedelta, timezone
from sqlalchemy import delete
from sqlalchemy.orm import Session

from backend.app.models import Event


def run_retention(db: Session, retention_days: int = 90) -> int:
    """
    Delete events older than retention_days.

    Returns the number of deleted events.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)
    result = db.execute(
        delete(Event).where(Event.ts < cutoff)
    )
    db.commit()
    return result.rowcount or 0
