"""Pairing API routes."""

from fastapi import APIRouter, Depends, HTTPException, Request, status
from datetime import datetime, timedelta, timezone
import secrets
import hashlib
from sqlalchemy.orm import Session
from sqlalchemy import select

from backend.app.core.database import get_db
from backend.app.models import Child, Device
from backend.app.schemas.pairing import (
    PairingGenerateRequest,
    PairingGenerateResponse,
    PairingVerifyRequest,
    PairingVerifyResponse,
    PairingRefreshRequest,
    PairingRefreshResponse,
)
from backend.app.api.auth import get_current_parent, require_csrf
from backend.app.services.pairing import (
    create_pairing_code,
    verify_pairing_code,
    PairingError,
)
from backend.app.services.audit_log import create_audit_log
from backend.app.schemas.audit_log import AuditAction

router = APIRouter(prefix="/pairing", tags=["Pairing"])

# Type alias for the auth dependency return type
AuthTuple = tuple["AuthService", "Parent"]


@router.post(
    "/generate",
    response_model=PairingGenerateResponse,
    summary="Generate a pairing code for device enrollment",
    dependencies=[Depends(require_csrf)],
)
def generate_pairing_code(
    request: Request,
    data: PairingGenerateRequest,
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> PairingGenerateResponse:
    """Generate a pairing code for the specified child. Parent must own the child."""
    auth_service, parent = auth

    # Verify child belongs to parent
    child = db.get(Child, data.child_id)
    if not child or child.parent_id != parent.id:
        raise HTTPException(status_code=404, detail="Child not found")

    from backend.app.core.crypto import decrypt_sensitive

    def _decrypt_field(encrypted: str | None, plaintext: str | None) -> str | None:
        if encrypted is not None:
            return decrypt_sensitive(encrypted)
        return plaintext

    decrypted_name = _decrypt_field(child.name_encrypted, child.name)

    try:
        raw_code, pairing_code = create_pairing_code(
            db, parent.id, data.child_id, data.device_name
        )
    except PairingError as e:
        raise HTTPException(status_code=422, detail=e.message)

    from backend.app.core.config import PAIRING_CODE_EXPIRY_SECONDS

    # Audit log
    create_audit_log(
        db, request, parent.id,
        action=AuditAction.PAIRING_GENERATED,
        target_type="pairing_code",
        target_id=pairing_code.id,
        child_id=data.child_id,
        new_value={"code_id": pairing_code.id, "device_name": data.device_name, "expires_in": PAIRING_CODE_EXPIRY_SECONDS},
    )
    db.commit()

    return PairingGenerateResponse(
        code=raw_code,
        expires_in_seconds=PAIRING_CODE_EXPIRY_SECONDS,
        child_name=decrypted_name,
        device_name=data.device_name,
        state={},  # Dashboard state - populated by frontend
    )


@router.post(
    "/verify",
    response_model=PairingVerifyResponse,
    summary="Verify pairing code and register device (Agent calls this)",
)
def verify_pairing_code_endpoint(
    data: PairingVerifyRequest,
    db: Session = Depends(get_db),
) -> PairingVerifyResponse:
    """Verify pairing code and create device. Called by Windows Agent."""
    try:
        device, device_token, refresh_token = verify_pairing_code(db, data.child_id, data.code)
    except PairingError as e:
        error_msg = e.message
        if "expired" in error_msg.lower():
            raise HTTPException(status_code=410, detail=error_msg)
        elif "exhausted" in error_msg.lower() or "attempts" in error_msg.lower():
            raise HTTPException(status_code=422, detail=error_msg)
        else:
            raise HTTPException(status_code=422, detail=error_msg)

    # Audit log for successful pairing
    from backend.app.services.audit_log import create_audit_log
    from backend.app.schemas.audit_log import AuditAction
    from backend.app.models import Child
    # Create a mock request object for audit logging
    class MockRequest:
        headers = {}
        client = type('obj', (object,), {'host': 'agent'})
    mock_request = MockRequest()
    # Get parent_id from child
    child = db.get(Child, data.child_id)
    parent_id = child.parent_id if child else None
    create_audit_log(
        db, mock_request, parent_id,
        action=AuditAction.PAIRING_VERIFIED,
        target_type="device",
        target_id=device.id,
        child_id=data.child_id,
        new_value={"device_id": device.id, "device_name": device.name},
    )

    return PairingVerifyResponse(
        device={
            "id": device.id,
            "child_id": device.child_id,
            "name": device.name,
            "os_version": device.os_version,
            "agent_version": device.agent_version,
            "ip_address": device.ip_address,
            "is_locked": device.is_locked,
            "lock_message": device.lock_message,
            "paused_until": device.paused_until.isoformat() if device.paused_until else None,
            "last_seen_at": device.last_seen_at.isoformat() if device.last_seen_at else None,
            "applied_policy_version": device.applied_policy_version,
            "pending_data_wipe_at": device.pending_data_wipe_at.isoformat() if device.pending_data_wipe_at else None,
            "created_at": device.created_at.isoformat() if device.created_at else None,
            "updated_at": device.updated_at.isoformat() if device.updated_at else None,
        },
        device_token=device_token,
        refresh_token=refresh_token,
        access_token_expires_in=15 * 60,
        state={},  # Dashboard state - populated by frontend
    )


@router.post(
    "/refresh",
    response_model=PairingRefreshResponse,
    summary="Rotate device access and refresh tokens",
)
def refresh_device_tokens(
    data: PairingRefreshRequest,
    db: Session = Depends(get_db),
) -> PairingRefreshResponse:
    """Rotate refresh tokens and issue a new 15-minute access token."""
    from backend.app.services.auth import _hash_token

    device = db.get(Device, data.device_id)
    if device is None or not device.is_active:
        raise HTTPException(status_code=401, detail="Device revoked or not found")

    now = datetime.now(timezone.utc)
    refresh_hash = _hash_token(data.refresh_token)

    if device.refresh_token_reused_at is not None:
        raise HTTPException(status_code=401, detail="Refresh token family revoked")

    if device.refresh_token_hash is None:
        raise HTTPException(status_code=401, detail="Refresh token not configured")

    if device.refresh_token_expires_at is not None:
        expires_at = device.refresh_token_expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if now >= expires_at:
            raise HTTPException(status_code=401, detail="Refresh token expired")

    if refresh_hash == device.refresh_token_previous_hash:
        device.refresh_token_reused_at = now
        device.refresh_token_used_at = now
        device.is_active = False
        db.commit()
        raise HTTPException(status_code=401, detail="Refresh token reuse detected; device revoked")

    if refresh_hash != device.refresh_token_hash:
        raise HTTPException(status_code=401, detail="Invalid refresh token")

    old_refresh_hash = device.refresh_token_hash
    access_token = secrets.token_urlsafe(32)
    refresh_token = secrets.token_urlsafe(32)

    device.device_token_hash = _hash_token(access_token)
    device.access_token_expires_at = now + timedelta(minutes=15)
    device.refresh_token_previous_hash = old_refresh_hash
    device.refresh_token_hash = _hash_token(refresh_token)
    device.refresh_token_expires_at = now + timedelta(days=30)
    device.refresh_token_used_at = now
    db.commit()

    return PairingRefreshResponse(
        device_id=device.id,
        device_token=access_token,
        refresh_token=refresh_token,
        access_token_expires_in=15 * 60,
    )
