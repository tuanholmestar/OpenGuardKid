"""Audit Log API routes."""

from fastapi import APIRouter, Depends, Query, Request, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session
from typing import Optional
from datetime import datetime
import json

from backend.app.core.database import get_db
from backend.app.models import AuditLog, Child
from backend.app.schemas.audit_log import (
    AuditLogFilter,
    AuditLogListResponse,
    AuditLogResponse,
)
from backend.app.api.auth import get_current_parent
from backend.app.services.audit_log import get_audit_logs

router = APIRouter(prefix="/audit-logs", tags=["Audit Logs"])

# Type alias for the auth dependency return type
AuthTuple = tuple["AuthService", "Parent"]


def _log_to_response(log) -> AuditLogResponse:
    """Convert AuditLog model to AuditLogResponse schema.

    Task A: old_value/new_value are AES-GCM encrypted at rest. We decrypt
    them here (falling back to plaintext for legacy un-backfilled rows).
    """
    # Parse JSON strings to dicts if needed
    def parse_value(v):
        if v is None:
            return None
        if isinstance(v, dict):
            return v
        if isinstance(v, str):
            try:
                parsed = json.loads(v)
                # If parsed result is a string, wrap it in dict
                if isinstance(parsed, str):
                    return {"value": parsed}
                return parsed
            except json.JSONDecodeError:
                # Non-JSON string - wrap in dict
                return {"value": v}
        return v

    from backend.app.services.audit_log import get_audit_log_plaintext

    old_plain, new_plain = get_audit_log_plaintext(log)

    return AuditLogResponse(
        id=log.id,
        parent_id=log.parent_id,
        child_id=log.child_id,
        actor=log.actor,
        action=log.action,
        target_type=log.target_type,
        target_id=log.target_id,
        target=f"{log.target_type}/{log.target_id}" if log.target_type and log.target_id else None,
        old_value=parse_value(old_plain),
        new_value=parse_value(new_plain),
        ip_address=log.ip_address,
        created_at=log.created_at.isoformat() if log.created_at else None,
    )


@router.get(
    "",
    response_model=AuditLogListResponse,
    summary="Get audit logs for current parent",
)
def list_audit_logs(
    request: Request,
    action: Optional[str] = Query(None, description="Filter by action"),
    target_type: Optional[str] = Query(None, description="Filter by target type"),
    target_id: Optional[str] = Query(None, description="Filter by target ID"),
    child_id: Optional[str] = Query(None, description="Filter by child ID"),
    start_date: Optional[datetime] = Query(None, description="Filter by start date (ISO 8601)"),
    end_date: Optional[datetime] = Query(None, description="Filter by end date (ISO 8601)"),
    page: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(50, ge=1, le=100, description="Page size"),
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> AuditLogListResponse:
    """Get audit logs for the authenticated parent with optional filters."""
    _, parent = auth

    filters = {}
    if action:
        filters["action"] = action
    if target_type:
        filters["target_type"] = target_type
    if target_id:
        filters["target_id"] = target_id
    if child_id:
        filters["child_id"] = child_id
    if start_date:
        filters["start_date"] = start_date
    if end_date:
        filters["end_date"] = end_date

    if getattr(parent, "role", "parent") == "child-view":
        assigned = parent.child_view_child_id
        if not assigned:
            return AuditLogListResponse(logs=[], total=0, page=page, page_size=page_size)
        if child_id is not None and child_id != assigned:
            raise HTTPException(status_code=404, detail="Child not found")
        child = db.get(Child, assigned)
        if child is None:
            return AuditLogListResponse(logs=[], total=0, page=page, page_size=page_size)
        filters["child_id"] = assigned
        parent_id = child.parent_id
    else:
        parent_id = parent.id

    logs, total = get_audit_logs(db, parent_id, filters, page, page_size)

    return AuditLogListResponse(
        logs=[_log_to_response(log) for log in logs],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/{log_id}",
    response_model=AuditLogResponse,
    summary="Get audit log detail by ID",
)
def get_audit_log(
    log_id: int,
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> AuditLogResponse:
    """Get audit log detail. Parent must own the log; child-view its assigned child's log."""
    _, parent = auth

    if getattr(parent, "role", "parent") == "child-view":
        assigned = parent.child_view_child_id
        child = db.get(Child, assigned) if assigned else None
        if child is None:
            raise HTTPException(status_code=404, detail="Audit log not found")
        log = db.execute(
            select(AuditLog).where(
                AuditLog.id == log_id,
                AuditLog.parent_id == child.parent_id,
                AuditLog.child_id == assigned,
            )
        ).scalar_one_or_none()
    else:
        log = db.execute(
            select(AuditLog).where(
                AuditLog.id == log_id,
                AuditLog.parent_id == parent.id,
            )
        ).scalar_one_or_none()

    if not log:
        raise HTTPException(status_code=404, detail="Audit log not found")

    return _log_to_response(log)
