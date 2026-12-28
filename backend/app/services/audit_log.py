"""Audit log service for recording important actions."""

import json
import re
from typing import Optional, Dict, Any, List
from datetime import datetime, timezone

from sqlalchemy import select, func
from sqlalchemy.orm import Session

from backend.app.models import AuditLog, Parent
from backend.app.core.config import TRUSTED_PROXY_COUNT
from backend.app.core.crypto import encrypt_sensitive, decrypt_sensitive, EncryptionKeyError


def _get_client_ip(request) -> str:
    """
    Get client IP address from request.

    Uses X-Forwarded-For if trusted proxy is configured, otherwise uses direct connection.
    """
    if TRUSTED_PROXY_COUNT > 0:
        # Get X-Forwarded-For header
        forwarded_for = request.headers.get("X-Forwarded-For")
        if forwarded_for:
            # Take the first IP (client IP) after trusted proxies
            ips = [ip.strip() for ip in forwarded_for.split(",")]
            if len(ips) > TRUSTED_PROXY_COUNT:
                return ips[-(TRUSTED_PROXY_COUNT + 1)]
            return ips[0]

    # Fallback to direct connection
    if request.client:
        return request.client.host
    return "unknown"


def _sanitize_value(value: Any) -> Any:
    """
    Sanitize value for audit log - remove sensitive fields.
    """
    if isinstance(value, dict):
        sanitized = {}
        sensitive_keys = {
            "password", "password_hash", "confirm_password", "token", "token_hash",
            "device_token", "device_token_hash", "session_token", "csrf_token",
            "code", "code_hash", "secret", "private_key", "hmac_signature",
            "totp_secret", "totp_secret_encrypted", "totp_code",
            "recovery_codes", "totp_recovery_codes_hash_json", "otpauth_uri",
        }
        for k, v in value.items():
            if k.lower() not in sensitive_keys:
                sanitized[k] = _sanitize_value(v)
        return sanitized
    elif isinstance(value, list):
        return [_sanitize_value(v) for v in value]
    return value


def _decrypt_encrypted_field(
    encrypted: Optional[str],
    plaintext: Optional[str],
    field_name: str,
) -> Optional[str]:
    """
    Decrypt an encrypted audit-log value, falling back to plaintext legacy data.

    Task A: new writes populate the encrypted column; legacy rows (encrypted is NULL)
    are read from plaintext. If an encrypted value exists but decryption fails, we
    raise rather than silently falling back to plaintext (which could be stale/missing).
    """
    if encrypted is not None:
        try:
            return decrypt_sensitive(encrypted)
        except EncryptionKeyError:
            # If we have encrypted data but can't decrypt it (missing/wrong key),
            # we must NOT fall back to plaintext. The plaintext column may be
            # stale or absent, and falling back would leak or return incorrect data.
            raise
    # Legacy row: encrypted column not yet populated (pre-backfill or pre-encryption).
    return plaintext


def create_audit_log(
    db: Session,
    request,
    parent_id: str,
    action: str,
    target_type: str,
    target_id: Optional[str] = None,
    child_id: Optional[str] = None,
    old_value: Optional[Dict] = None,
    new_value: Optional[Dict] = None,
) -> AuditLog:
    """
    Create an audit log entry.
    
    Args:
        db: Database session
        request: FastAPI request object (for IP extraction)
        parent_id: ID of the parent performing the action
        action: Action type (use AuditAction constants)
        target_type: Target resource type (e.g., "child", "device", "policy")
        target_id: Optional target resource ID
        child_id: Optional child ID related to the action
        old_value: Optional previous state (sanitized)
        new_value: Optional new state (sanitized)
        
    Returns:
        Created AuditLog entry
    """
    ip_address = _get_client_ip(request)
    
    # Sanitize sensitive data
    sanitized_old = _sanitize_value(old_value) if old_value else None
    sanitized_new = _sanitize_value(new_value) if new_value else None

    # Task A: Encrypt old_value/new_value at rest via AES-GCM.
    # New writes populate the encrypted columns and never write plaintext.
    old_ciphertext = encrypt_sensitive(json.dumps(sanitized_old)) if sanitized_old else None
    new_ciphertext = encrypt_sensitive(json.dumps(sanitized_new)) if sanitized_new else None

    audit_log = AuditLog(
        parent_id=parent_id,
        child_id=child_id,
        actor="parent",  # Could be "parent", "agent", "system"
        action=action,
        target_type=target_type,
        target_id=target_id,
        old_value_encrypted=old_ciphertext,
        new_value_encrypted=new_ciphertext,
        ip_address=ip_address,
    )
    db.add(audit_log)
    db.flush()
    return audit_log


def get_audit_log_plaintext(log: AuditLog) -> tuple[Optional[str], Optional[str]]:
    """
    Decrypt old_value/new_value from an AuditLog ORM object.

    Returns (old_value, new_value) as JSON strings (or None).
    New rows have encrypted columns populated; legacy rows have plaintext in
    old_value/new_value. If decryption of an encrypted value fails, we raise
    rather than silently returning stale plaintext.
    """
    old_plain = _decrypt_encrypted_field(
        log.old_value_encrypted, log.old_value, "old_value"
    )
    new_plain = _decrypt_encrypted_field(
        log.new_value_encrypted, log.new_value, "new_value"
    )
    return old_plain, new_plain


_CHILD_VIEW_SENSITIVE_SUBSTRINGS = ("token", "secret", "password", "hash", "key")


def _is_sensitive_key_for_child_view(key: str) -> bool:
    """Return True if a dict key should be redacted from child-view audit responses."""
    lowered = key.lower()
    if any(sub in lowered for sub in _CHILD_VIEW_SENSITIVE_SUBSTRINGS):
        return True
    parts = set(re.split(r"[^a-z0-9]+", lowered))
    return "ip" in parts


def redact_sensitive_for_child_view(value: Any) -> Any:
    """Recursively scrub sensitive keys from audit log dicts for child-view responses."""
    if isinstance(value, dict):
        return {
            k: redact_sensitive_for_child_view(v)
            for k, v in value.items()
            if not _is_sensitive_key_for_child_view(str(k))
        }
    if isinstance(value, list):
        return [redact_sensitive_for_child_view(item) for item in value]
    return value


def get_audit_logs_for_child(
    db: Session,
    child_id: str,
    filters: Optional[Dict] = None,
    page: int = 1,
    page_size: int = 50,
) -> tuple[List[AuditLog], int]:
    """Get audit logs scoped strictly to a single child (used by child-view accounts)."""
    query = select(AuditLog).where(AuditLog.child_id == child_id)
    count_query = select(func.count(AuditLog.id)).where(AuditLog.child_id == child_id)

    if filters:
        if filters.get("action"):
            query = query.where(AuditLog.action == filters["action"])
            count_query = count_query.where(AuditLog.action == filters["action"])
        if filters.get("target_type"):
            query = query.where(AuditLog.target_type == filters["target_type"])
            count_query = count_query.where(AuditLog.target_type == filters["target_type"])
        if filters.get("target_id"):
            query = query.where(AuditLog.target_id == filters["target_id"])
            count_query = count_query.where(AuditLog.target_id == filters["target_id"])
        if filters.get("start_date"):
            query = query.where(AuditLog.created_at >= filters["start_date"])
            count_query = count_query.where(AuditLog.created_at >= filters["start_date"])
        if filters.get("end_date"):
            query = query.where(AuditLog.created_at <= filters["end_date"])
            count_query = count_query.where(AuditLog.created_at <= filters["end_date"])

    query = query.order_by(AuditLog.created_at.desc())
    query = query.offset((page - 1) * page_size).limit(page_size)

    logs = db.execute(query).scalars().all()
    total = db.execute(count_query).scalar() or 0

    return logs, total


def get_audit_logs(
    db: Session,
    parent_id: str,
    filters: Optional[Dict] = None,
    page: int = 1,
    page_size: int = 50,
) -> tuple[List[AuditLog], int]:
    """
    Get audit logs for a parent with optional filters.

    Returns:
        Tuple of (logs, total_count)
    """
    query = select(AuditLog).where(AuditLog.parent_id == parent_id)
    count_query = select(func.count(AuditLog.id)).where(AuditLog.parent_id == parent_id)

    if filters:
        if filters.get("action"):
            query = query.where(AuditLog.action == filters["action"])
            count_query = count_query.where(AuditLog.action == filters["action"])
        if filters.get("target_type"):
            query = query.where(AuditLog.target_type == filters["target_type"])
            count_query = count_query.where(AuditLog.target_type == filters["target_type"])
        if filters.get("target_id"):
            query = query.where(AuditLog.target_id == filters["target_id"])
            count_query = count_query.where(AuditLog.target_id == filters["target_id"])
        if filters.get("child_id"):
            query = query.where(AuditLog.child_id == filters["child_id"])
            count_query = count_query.where(AuditLog.child_id == filters["child_id"])
        if filters.get("start_date"):
            query = query.where(AuditLog.created_at >= filters["start_date"])
            count_query = count_query.where(AuditLog.created_at >= filters["start_date"])
        if filters.get("end_date"):
            query = query.where(AuditLog.created_at <= filters["end_date"])
            count_query = count_query.where(AuditLog.created_at <= filters["end_date"])

    # Order by created_at desc
    query = query.order_by(AuditLog.created_at.desc())

    # Pagination
    query = query.offset((page - 1) * page_size).limit(page_size)

    logs = db.execute(query).scalars().all()
    total = db.execute(count_query).scalar() or 0

    return logs, total
