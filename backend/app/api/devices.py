"""Devices API routes."""

import secrets
from datetime import datetime, timezone, timedelta
from typing import Any, Dict
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.models import Device, Child, Event, Policy
from backend.app.api.children import get_effective_bonus_today_min
from backend.app.schemas.devices import (
    DeviceCommandRequest,
    DeviceCommandResponse,
    DeviceCreateRequest,
    DeviceListResponse,
    DeviceResponse,
    DeviceStatusResponse,
    DeviceUpdateRequest,
    LegalUninstallRequest,
)
from backend.app.api.auth import get_current_parent, require_csrf
from backend.app.api.ws_agent import push_urgent_command
from backend.app.services.ownership import (
    get_device_for_parent,
    get_devices_for_parent,
    OwnershipError,
)
from backend.app.services.audit_log import create_audit_log
from backend.app.schemas.audit_log import AuditAction
from backend.app.models import Command
from backend.app.services.auth import verify_password

router = APIRouter(prefix="/devices", tags=["Devices"])

# Type alias for the auth dependency return type
AuthTuple = tuple["AuthService", "Parent"]


def _device_to_response(device: Device) -> DeviceResponse:
    """Convert Device model to DeviceResponse schema."""
    return DeviceResponse(
        id=device.id,
        child_id=device.child_id,
        name=device.name,
        os_version=device.os_version,
        agent_version=device.agent_version,
        ip_address=device.ip_address,
        is_locked=device.is_locked,
        lock_message=device.lock_message,
        paused_until=device.paused_until.isoformat() if device.paused_until else None,
        last_seen_at=device.last_seen_at.isoformat() if device.last_seen_at else None,
        applied_policy_version=device.applied_policy_version,
        pending_data_wipe_at=device.pending_data_wipe_at.isoformat() if device.pending_data_wipe_at else None,
        data_wipe_completed_at=device.data_wipe_completed_at.isoformat() if device.data_wipe_completed_at else None,
        created_at=device.created_at.isoformat() if device.created_at else None,
        updated_at=device.updated_at.isoformat() if device.updated_at else None,
    )


def _device_to_status(device: Device, child: Child) -> DeviceStatusResponse:
    """Convert Device model to DeviceStatusResponse schema for dashboard."""
    # Determine if device is online (seen within last 5 minutes)
    from datetime import datetime, timezone, timedelta
    now = datetime.now(timezone.utc)
    online = False
    last_sync_epoch = None
    if device.last_seen_at:
        delta = now - device.last_seen_at
        online = delta < timedelta(minutes=5)
        last_sync_epoch = int(device.last_seen_at.timestamp())
    
    return DeviceStatusResponse(
        id=device.id,
        name=device.name,
        os=device.os_version,
        online=online,
        is_locked=device.is_locked,
        paused_until=device.paused_until.strftime("%H:%M") if device.paused_until else None,
        lock_message=device.lock_message,
        agent_version=device.agent_version,
        last_sync=device.last_seen_at.isoformat() if device.last_seen_at else None,
        last_sync_epoch=last_sync_epoch,
        policy_version=device.applied_policy_version,
        ip_address=device.ip_address,
    )


@router.get(
    "",
    response_model=DeviceListResponse,
    summary="List devices belonging to current parent's children",
)
def list_devices(
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> DeviceListResponse:
    """Get all devices belonging to children of the authenticated parent."""
    _, parent = auth

    devices = get_devices_for_parent(db, parent.id)

    return DeviceListResponse(devices=[_device_to_response(device) for device in devices])


@router.get(
    "/{device_id}",
    response_model=DeviceResponse,
    summary="Get device details by ID",
)
def get_device(
    device_id: str,
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> DeviceResponse:
    """Get device details. Parent must own the device through child."""
    _, parent = auth

    try:
        device = get_device_for_parent(db, device_id, parent.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Device not found")

    return _device_to_response(device)


@router.get(
    "/{device_id}/status",
    response_model=DeviceStatusResponse,
    summary="Get device status for dashboard",
)
def get_device_status(
    device_id: str,
    child_id: str = Query(..., description="Child ID for additional validation"),
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> DeviceStatusResponse:
    """Get device status. Parent must own the device through child."""
    _, parent = auth

    try:
        device = get_device_for_parent(db, device_id, parent.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Device not found")

    # Additional validation: ensure device belongs to the specified child
    if device.child_id != child_id:
        raise HTTPException(status_code=404, detail="Device not found")

    # Get child for name in status
    child = db.get(Child, child_id)
    if not child:
        raise HTTPException(status_code=404, detail="Child not found")

    return _device_to_status(device, child)


@router.patch(
    "/{device_id}",
    response_model=DeviceResponse,
    summary="Update device information",
    dependencies=[Depends(require_csrf)],
)
def update_device(
    request: Request,
    device_id: str,
    data: DeviceUpdateRequest,
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> DeviceResponse:
    """Update device information. Parent must own the device through child."""
    _, parent = auth

    try:
        device = get_device_for_parent(db, device_id, parent.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Device not found")

    # Store old values for audit log
    old_value = {
        "name": device.name,
        "os_version": device.os_version,
        "agent_version": device.agent_version,
    }

    # Update only provided fields (excluding sensitive fields)
    if data.name is not None:
        device.name = data.name
    if data.os_version is not None:
        device.os_version = data.os_version
    if data.agent_version is not None:
        device.agent_version = data.agent_version

    db.commit()
    db.refresh(device)

    # Audit log
    new_value = {
        "name": device.name,
        "os_version": device.os_version,
        "agent_version": device.agent_version,
    }
    from backend.app.services.audit_log import create_audit_log
    from backend.app.schemas.audit_log import AuditAction
    create_audit_log(
        db, request, parent.id,
        action=AuditAction.DEVICE_CREATED,  # Reuse for update
        target_type="device",
        target_id=device.id,
        child_id=device.child_id,
        old_value=old_value,
        new_value=new_value,
    )

    return _device_to_response(device)


@router.post(
    "/{device_id}/legal-uninstall",
    summary="Confirm and revoke a legally uninstalled device",
    dependencies=[Depends(require_csrf)],
)
def confirm_legal_uninstall(
    request: Request,
    device_id: str,
    data: LegalUninstallRequest,
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Require parent authentication to revoke a device for a legitimate uninstall."""
    _, parent = auth
    try:
        device = get_device_for_parent(db, device_id, parent.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Device not found")
    if not verify_password(data.password, parent.password_hash):
        raise HTTPException(status_code=403, detail="Invalid parent password")

    device.is_active = False
    device.refresh_token_hash = None
    device.refresh_token_previous_hash = None
    device.refresh_token_expires_at = None
    db.commit()
    create_audit_log(
        db,
        request,
        parent.id,
        action=AuditAction.LEGAL_UNINSTALL_CONFIRMED,
        target_type="device",
        target_id=device.id,
        child_id=device.child_id,
        old_value={"is_active": True},
        new_value={"is_active": False, "reason": "legal_parent_authenticated_uninstall"},
    )
    db.commit()
    return {"device_id": device.id, "revoked": True}


@router.delete(
    "/{device_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete (revoke) a device",
    dependencies=[Depends(require_csrf)],
)
def delete_device(
    request: Request,
    device_id: str,
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> None:
    """Delete a device and all related data (cascade). Parent must own the device through child."""
    _, parent = auth

    try:
        device = get_device_for_parent(db, device_id, parent.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Device not found")

    # Store values for audit log before deletion
    old_value = {
        "id": device.id,
        "name": device.name,
        "child_id": device.child_id,
        "os_version": device.os_version,
        "agent_version": device.agent_version,
    }

    db.delete(device)
    db.commit()

    # Audit log
    from backend.app.services.audit_log import create_audit_log
    from backend.app.schemas.audit_log import AuditAction
    create_audit_log(
        db, request, parent.id,
        action=AuditAction.DEVICE_DELETED,
        target_type="device",
        target_id=device_id,
        child_id=device.child_id,
        old_value=old_value,
    )

    return None


@router.post(
    "/{device_id}/commands",
    response_model=DeviceCommandResponse,
    summary="Send emergency command to device",
    dependencies=[Depends(require_csrf)],
)
async def send_device_command(
    request: Request,
    device_id: str,
    data: DeviceCommandRequest,
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> DeviceCommandResponse:
    """Send command to device (lock, unlock, bonus_15m, pause_2h, wipe_cache). Parent must own the device through child."""
    _, parent = auth

    try:
        device = get_device_for_parent(db, device_id, parent.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Device not found")

    # Additional validation: ensure device belongs to the specified child
    if device.child_id != data.child_id:
        raise HTTPException(status_code=404, detail="Device not found")

    child = db.get(Child, device.child_id)
    if not child:
        raise HTTPException(status_code=404, detail="Child not found")

    now = datetime.now(timezone.utc)
    today = now.date()

    # Store old values for audit log
    old_value = {
        "is_locked": device.is_locked,
        "lock_message": device.lock_message,
        "paused_until": device.paused_until.isoformat() if device.paused_until else None,
        "pending_data_wipe_at": device.pending_data_wipe_at.isoformat() if device.pending_data_wipe_at else None,
        "bonus_today_min": get_effective_bonus_today_min(child, today),
    }

    # Execute command
    if data.command == "lock":
        if not data.message:
            raise HTTPException(status_code=422, detail="Message required for lock command")
        device.is_locked = True
        device.lock_message = data.message
        device.paused_until = None
        feedback_title = "Device Locked"
        feedback_detail = f"Device '{device.name}' has been locked. {data.message}"
    elif data.command == "unlock":
        device.is_locked = False
        device.lock_message = None
        device.paused_until = None
        feedback_title = "Device Unlocked"
        feedback_detail = f"Device '{device.name}' has been unlocked."
    elif data.command == "bonus_15m":
        if child.bonus_date == today:
            child.bonus_today_min = int(child.bonus_today_min or 0) + 15
        else:
            child.bonus_today_min = 15
            child.bonus_date = today

        active_policy = db.execute(
            select(Policy).where(Policy.child_id == child.id, Policy.is_active == True)  # noqa: E712
        ).scalar_one_or_none()
        if active_policy is not None:
            db.add(
                Event(
                    ts=now,
                    device_id=device.id,
                    child_id=child.id,
                    type="override_granted",
                    subject="bonus_15m",
                    duration_sec=900,
                    policy_id=active_policy.id,
                )
            )

        feedback_title = "Bonus Time Granted"
        feedback_detail = f"15 minutes bonus time granted for device '{device.name}'."
    elif data.command == "pause_2h":
        # Strictly cap pause at server now + 2 hours (never stack or extend beyond 2h)
        max_pause_until = now + timedelta(hours=2)
        device.paused_until = max_pause_until
        feedback_title = "Device Paused"
        feedback_detail = f"Device '{device.name}' paused for 2 hours."
    elif data.command == "wipe_cache":
        device.pending_data_wipe_at = now
        feedback_title = "Cache Wipe Requested"
        feedback_detail = f"Data wipe requested for device '{device.name}'."
    else:
        raise HTTPException(status_code=422, detail="Invalid command")

    db.commit()
    db.refresh(device)
    db.refresh(child)

    # Audit log
    new_value = {
        "is_locked": device.is_locked,
        "lock_message": device.lock_message,
        "paused_until": device.paused_until.isoformat() if device.paused_until else None,
        "pending_data_wipe_at": device.pending_data_wipe_at.isoformat() if device.pending_data_wipe_at else None,
        "bonus_today_min": get_effective_bonus_today_min(child, today),
    }
    from backend.app.services.audit_log import create_audit_log
    from backend.app.schemas.audit_log import AuditAction
    create_audit_log(
        db, request, parent.id,
        action=AuditAction.DEVICE_COMMAND,
        target_type="device",
        target_id=device.id,
        child_id=device.child_id,
        old_value=old_value,
        new_value=new_value,
    )

    # Create command record for tracking and Agent acknowledgement
    command_id = secrets.token_urlsafe(24)
    expires_at = now + timedelta(hours=24)
    parameters: Dict[str, Any] = {
        "message": data.message,
        "child_id": data.child_id,
    }
    if data.command == "wipe_cache":
        parameters["requested_at"] = now.isoformat()
    command = Command(
        id=command_id,
        device_id=device.id,
        command_type=data.command,
        status="pending",
        parameters_json=parameters,
        issued_by=parent.id,
        expires_at=expires_at,
    )
    db.add(command)
    db.commit()
    db.refresh(device)

    # Push urgent command to Agent over WebSocket if connected (sub-second delivery).
    # If the Agent is offline it will pick up the command on the next heartbeat poll.
    try:
        await push_urgent_command(
            device.id,
            {
                "type": "urgent_command",
                "command_id": command.id,
                "command_type": command.command_type,
                "parameters": command.parameters_json,
                "issued_at": command.created_at.isoformat() if command.created_at else None,
                "expires_at": command.expires_at.isoformat() if command.expires_at else None,
            },
        )
    except Exception:
        # WebSocket push is best-effort; heartbeat poll remains the fallback.
        pass

    # Return response with dashboard state placeholder
    return DeviceCommandResponse(
        feedback_title=feedback_title,
        feedback_detail=feedback_detail,
        state={},  # Dashboard state - populated by frontend after command
    )
