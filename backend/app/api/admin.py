"""Admin operational API routes (non-PII aggregate metrics only)."""

from typing import Any, Dict

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.api.deps import require_roles
from backend.app.core.database import get_db
from backend.app.models import Child, Device, Parent, Policy
from backend.app.services.retention import retention_scheduler

router = APIRouter(prefix="/admin", tags=["Admin"])


@router.get(
    "/system-status",
    summary="Get non-PII aggregate operational counts and scheduler status (Admin only)",
)
def get_system_status(
    _auth: tuple = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Return ONLY non-PII aggregate system metrics and retention scheduler status.

    Never returns parent emails, child names, events, or any personal data.
    """
    parents_count = int(db.execute(select(func.count(Parent.id))).scalar() or 0)
    children_count = int(db.execute(select(func.count(Child.id))).scalar() or 0)
    devices_count = int(db.execute(select(func.count(Device.id))).scalar() or 0)
    active_policies_count = int(
        db.execute(
            select(func.count(Policy.id)).where(Policy.is_active == True)  # noqa: E712
        ).scalar()
        or 0
    )

    return {
        "parents_count": parents_count,
        "children_count": children_count,
        "devices_count": devices_count,
        "active_policies_count": active_policies_count,
        "retention_scheduler_status": retention_scheduler.get_status(),
    }
