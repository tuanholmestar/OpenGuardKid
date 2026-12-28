"""Device command management API routes."""

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from datetime import datetime, timezone
from typing import Optional, List

from backend.app.core.database import get_db
from backend.app.models import Command, Device, Child
from backend.app.schemas.command import (
    CommandResponse,
    CommandListResponse,
    CommandAckResponse,
)
from backend.app.api.deps import get_current_device
from backend.app.api.auth import get_current_parent, require_csrf
from backend.app.services.ownership import get_device_for_parent, OwnershipError
from backend.app.services.audit_log import create_audit_log
from backend.app.schemas.audit_log import AuditAction

router = APIRouter(prefix="/commands", tags=["Commands"])

AuthTuple = tuple["AuthService", "Parent"]


def _command_to_response(command: Command) -> CommandResponse:
    return CommandResponse(
        id=command.id,
        device_id=command.device_id,
        command_type=command.command_type,
        status=command.status,
        parameters=command.parameters_json,
        issued_by=command.issued_by,
        expires_at=command.expires_at.isoformat() if command.expires_at else None,
        acknowledged_at=command.acknowledged_at.isoformat() if command.acknowledged_at else None,
        created_at=command.created_at.isoformat() if command.created_at else None,
    )


@router.post(
    "/{command_id}/ack",
    response_model=CommandAckResponse,
    summary="Acknowledge a command (Agent)",
)
def acknowledge_command(
    command_id: str,
    device: Device = Depends(get_current_device),
    db: Session = Depends(get_db),
) -> CommandAckResponse:
    """Acknowledge a pending command. Only the target device can acknowledge."""
    command = db.execute(
        select(Command).where(Command.id == command_id, Command.device_id == device.id)
    ).scalar_one_or_none()

    if not command:
        raise HTTPException(status_code=404, detail="Command not found")

    # Idempotent ACK: duplicate acknowledgements by the owning device return 200 OK cleanly
    if command.status == "acknowledged":
        return CommandAckResponse(
            id=command.id,
            status=command.status,
            acknowledged_at=command.acknowledged_at.isoformat() if command.acknowledged_at else None,
        )

    if command.status != "pending":
        raise HTTPException(status_code=422, detail="Command is not in pending state")

    now = datetime.now(timezone.utc)
    # Expire commands past their expiry before acknowledging
    if command.expires_at and command.expires_at <= now:
        command.status = "expired"
        db.commit()
        raise HTTPException(status_code=422, detail="Command has expired")

    command.status = "acknowledged"
    command.acknowledged_at = now

    if command.command_type == "wipe_cache":
        device.pending_data_wipe_at = None
        device.data_wipe_completed_at = now

    # Audit log: parent_id is the child's parent (ownership chain)
    child = db.get(Child, device.child_id)
    parent_id = child.parent_id if child else None
    class MockRequest:
        headers = {}
        client = type("obj", (object,), {"host": "agent"})()
    create_audit_log(
        db, MockRequest(), parent_id,
        action=AuditAction.COMMAND_ACKNOWLEDGED,
        target_type="command",
        target_id=command.id,
        child_id=device.child_id,
        new_value={
            "command_id": command.id,
            "command_type": command.command_type,
            "status": "acknowledged",
        },
    )
    db.commit()

    return CommandAckResponse(
        id=command.id,
        status=command.status,
        acknowledged_at=command.acknowledged_at.isoformat() if command.acknowledged_at else None,
    )


@router.get(
    "",
    response_model=CommandListResponse,
    summary="List commands for a device (Dashboard, paginated)",
)
def list_commands(
    device_id: str = Query(..., description="Device ID to filter commands"),
    status_filter: Optional[str] = Query(default=None, alias="status", description="Filter by status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> CommandListResponse:
    """List commands. Parent must own the device through its child."""
    _, parent = auth

    try:
        device = get_device_for_parent(db, device_id, parent.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Device not found")

    query = select(Command).where(Command.device_id == device_id)
    count_query = select(func.count(Command.id)).where(Command.device_id == device_id)

    if status_filter:
        query = query.where(Command.status == status_filter)
        count_query = count_query.where(Command.status == status_filter)

    query = query.order_by(Command.created_at.desc())
    query = query.offset((page - 1) * page_size).limit(page_size)

    commands = db.execute(query).scalars().all()
    total = db.execute(count_query).scalar() or 0

    return CommandListResponse(
        commands=[_command_to_response(c) for c in commands],
        total=total,
        page=page,
        page_size=page_size,
    )
