"""Pairing service for device enrollment."""

import hashlib
import hmac
import secrets
import string
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select, delete, update
from sqlalchemy.orm import Session

from backend.app.core.config import (
    PAIRING_CODE_LENGTH,
    PAIRING_CODE_CHARS,
    PAIRING_CODE_EXPIRY_SECONDS,
    PAIRING_CODE_MAX_ATTEMPTS,
    PAIRING_PEPPER,
)
from backend.app.models import PairingCode, Device, Child, Parent
from backend.app.models.types import utc_now


class PairingError(Exception):
    """Raised when pairing validation fails."""
    def __init__(self, message: str):
        self.message = message
        super().__init__(self.message)


def _generate_raw_code() -> str:
    """Generate a random 8-character pairing code."""
    return ''.join(secrets.choice(PAIRING_CODE_CHARS) for _ in range(PAIRING_CODE_LENGTH))


def _hash_code(raw_code: str) -> str:
    """Create HMAC-SHA256 hash of pairing code using server pepper."""
    return hmac.new(
        PAIRING_PEPPER.encode(),
        raw_code.encode(),
        hashlib.sha256
    ).hexdigest()


def _verify_code(raw_code: str, code_hash: str) -> bool:
    """Verify a raw code against its stored hash using constant-time comparison."""
    computed_hash = _hash_code(raw_code)
    return secrets.compare_digest(computed_hash, code_hash)


def _generate_device_token() -> str:
    """Generate a secure device token."""
    return secrets.token_urlsafe(32)


def _hash_token(token: str) -> str:
    """Create SHA-256 hash of a token for storage."""
    return hashlib.sha256(token.encode()).hexdigest()


def create_pairing_code(
    db: Session,
    parent_id: str,
    child_id: str,
    device_name: str,
) -> tuple[str, PairingCode]:
    """
    Create a new pairing code.
    
    Returns:
        Tuple of (raw_code, pairing_code_model)
    """
    # Verify child belongs to parent
    child = db.get(Child, child_id)
    if not child or child.parent_id != parent_id:
        raise PairingError("Child not found or access denied")

    raw_code = _generate_raw_code()
    code_hash = _hash_code(raw_code)
    expires_at = utc_now() + timedelta(seconds=PAIRING_CODE_EXPIRY_SECONDS)

    pairing_code = PairingCode(
        parent_id=parent_id,
        child_id=child_id,
        code_hash=code_hash,
        device_name=device_name,
        max_attempts=PAIRING_CODE_MAX_ATTEMPTS,
        expires_at=expires_at,
    )
    db.add(pairing_code)
    db.flush()

    return raw_code, pairing_code


def verify_pairing_code(
    db: Session,
    child_id: str,
    raw_code: str,
) -> tuple[Device, str, str]:
    """
    Verify a pairing code and create device if valid.
    
    Uses atomic UPDATE with RETURNING to prevent race conditions.
    Only one concurrent request can successfully claim the same code.
    
    Returns:
        Tuple of (device_model, device_token)
        
    Raises:
        PairingError: If code is invalid, expired, or already used
    """
    code_hash = _hash_code(raw_code)
    now = utc_now()
    
    # First, check if a code with this hash exists for this child
    # This allows us to give specific error messages for the correct code
    existing_code = db.execute(
        select(PairingCode).where(
            PairingCode.child_id == child_id,
            PairingCode.code_hash == code_hash,
        )
    ).scalar_one_or_none()
    
    if existing_code:
        # This is the correct code (hash matches)
        # Check specific failure conditions
        if existing_code.used_at is not None:
            raise PairingError("Invalid pairing code")
        
        if now > existing_code.expires_at:
            # Mark as used and return expired error
            existing_code.used_at = now
            db.commit()
            raise PairingError("Pairing code expired")
        
        if existing_code.failed_attempts >= existing_code.max_attempts:
            # Mark as used and return exhausted error
            existing_code.used_at = now
            db.commit()
            raise PairingError("Pairing code exhausted")
        
        # Atomically claim the pairing code:
        # - Match by child_id and code_hash
        # - Must not be used (used_at IS NULL)
        # - Must not be expired
        # - Must not have exceeded max attempts
        # - Set used_at to now
        # - Return the claimed row (id, device_name) for device creation
        result = db.execute(
            update(PairingCode)
            .where(
                PairingCode.child_id == child_id,
                PairingCode.code_hash == code_hash,
                PairingCode.used_at == None,  # noqa: E712
                PairingCode.expires_at > now,
                PairingCode.failed_attempts < PairingCode.max_attempts,
            )
            .values(used_at=now)
            .returning(PairingCode.id, PairingCode.device_name)
        )
        
        row = result.first()
        
        if not row:
            # Race condition: another request claimed it between our check and the update
            # Or the code state changed - treat as invalid
            raise PairingError("Invalid pairing code")
        
        pairing_code_id, device_name = row
        
        # Create device within the same transaction
        device_id = secrets.token_urlsafe(24)
        access_token = _generate_device_token()
        refresh_token = _generate_device_token()
        access_token_hash = _hash_token(access_token)
        refresh_token_hash = _hash_token(refresh_token)
        now = utc_now()

        device = Device(
            id=device_id,
            child_id=child_id,
            name=device_name,
            device_token_hash=access_token_hash,
            access_token_expires_at=now + timedelta(minutes=15),
            refresh_token_hash=refresh_token_hash,
            refresh_token_expires_at=now + timedelta(days=30),
            applied_policy_version=0,
        )
        db.add(device)
        db.flush()
        
        db.commit()
        db.refresh(device)
        
        return device, access_token, refresh_token
    
    # No code with this hash exists for this child
    # This is a wrong code - increment failed_attempts on all unused codes for this child
    # (preserves original behavior for brute-force protection)
    unused_codes = db.execute(
        select(PairingCode).where(
            PairingCode.child_id == child_id,
            PairingCode.used_at == None,  # noqa: E712
        )
    ).scalars().all()
    
    exhausted = False
    for pc in unused_codes:
        pc.failed_attempts += 1
        if pc.failed_attempts >= pc.max_attempts:
            # Code exhausted, mark as used
            pc.used_at = now
            exhausted = True
    
    if unused_codes:
        db.commit()
    
    if exhausted:
        raise PairingError("Pairing code exhausted")
    raise PairingError("Invalid pairing code")


def cleanup_expired_pairing_codes(db: Session) -> int:
    """Remove expired and used pairing codes. Returns count of removed codes."""
    now = utc_now()
    result = db.execute(
        delete(PairingCode).where(
            (PairingCode.expires_at < now) | (PairingCode.used_at != None)  # noqa: E712
        )
    )
    db.commit()
    return result.rowcount
