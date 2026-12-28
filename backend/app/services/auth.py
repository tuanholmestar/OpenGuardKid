"""Authentication service for parent accounts."""

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlparse

from passlib.hash import argon2
from sqlalchemy import select, delete, func
from sqlalchemy.orm import Session

from backend.app.core.config import (
    MAX_FAILED_ATTEMPTS,
    LOCKOUT_DURATION_SECONDS,
    SESSION_EXPIRY_SECONDS,
    SESSION_COOKIE_NAME,
    CSRF_COOKIE_NAME,
    MAX_SESSIONS_PER_USER,
    ALLOWED_ORIGINS,
)
from backend.app.models import Parent, Session as SessionModel
from backend.app.models.audit_log import AuditLog


def hash_password(password: str) -> str:
    """Hash a password using Argon2id."""
    return argon2.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a password against its Argon2id hash."""
    try:
        return argon2.verify(password, password_hash)
    except Exception:
        return False


def _hash_token(token: str) -> str:
    """Create SHA-256 hash of a token for storage."""
    return hashlib.sha256(token.encode()).hexdigest()


def _verify_token(token: str, token_hash: str) -> bool:
    """Verify a token against its stored hash using constant-time comparison."""
    computed_hash = _hash_token(token)
    return secrets.compare_digest(computed_hash, token_hash)


def _normalize_origin(origin: str) -> tuple[str, str, int | None]:
    """
    Normalize an origin URL for comparison.
    Returns (scheme, hostname, port) where port is None for default ports.
    """
    parsed = urlparse(origin)
    scheme = parsed.scheme.lower()
    hostname = parsed.hostname.lower() if parsed.hostname else ""
    port = parsed.port
    
    # Normalize default ports
    if port == 80 and scheme == "http":
        port = None
    elif port == 443 and scheme == "https":
        port = None
    
    return (scheme, hostname, port)


def create_session(db: Session, user_id: str) -> tuple[str, str, SessionModel]:
    """Create a new session in database and return session_token, csrf_token, session_model."""
    # Enforce per-user session limit
    if MAX_SESSIONS_PER_USER > 0:
        # Count active (non-revoked, non-expired) sessions for this user
        now = datetime.now(timezone.utc)
        active_count = db.execute(
            select(func.count(SessionModel.id)).where(
                SessionModel.user_id == user_id,
                SessionModel.revoked == False,  # noqa: E712
                SessionModel.expires_at > now,
            )
        ).scalar() or 0
        
        if active_count >= MAX_SESSIONS_PER_USER:
            # Remove oldest active session(s) to make room
            excess = active_count - MAX_SESSIONS_PER_USER + 1
            oldest_sessions = db.execute(
                select(SessionModel).where(
                    SessionModel.user_id == user_id,
                    SessionModel.revoked == False,  # noqa: E712
                    SessionModel.expires_at > datetime.now(timezone.utc),
                ).order_by(SessionModel.created_at.asc()).limit(excess)
            ).scalars().all()
            
            for session in oldest_sessions:
                db.delete(session)
            db.flush()
    
    session_token = secrets.token_urlsafe(32)
    csrf_token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(seconds=SESSION_EXPIRY_SECONDS)

    session_model = SessionModel(
        user_id=user_id,
        session_token_hash=_hash_token(session_token),
        csrf_token_hash=_hash_token(csrf_token),
        revoked=False,
        created_at=now,
        expires_at=expires_at,
    )
    db.add(session_model)
    db.flush()

    return session_token, csrf_token, session_model


def get_session(db: Session, session_token: str) -> SessionModel | None:
    """Get session from database if valid, not expired, and not revoked."""
    if not session_token:
        return None

    token_hash = _hash_token(session_token)
    session = db.execute(
        select(SessionModel).where(SessionModel.session_token_hash == token_hash)
    ).scalar_one_or_none()

    if not session:
        return None

    now = datetime.now(timezone.utc)
    if session.revoked:
        return None
    if now > session.expires_at:
        # Clean up expired session
        db.delete(session)
        db.commit()
        return None

    return session


def revoke_session(db: Session, session_token: str) -> bool:
    """Revoke (delete) a session."""
    if not session_token:
        return False

    token_hash = _hash_token(session_token)
    result = db.execute(
        delete(SessionModel).where(SessionModel.session_token_hash == token_hash)
    )
    db.commit()
    return result.rowcount > 0


def revoke_all_user_sessions(db: Session, user_id: str) -> int:
    """Revoke all sessions for a user. Returns count of revoked sessions."""
    result = db.execute(
        delete(SessionModel).where(SessionModel.user_id == user_id)
    )
    db.commit()
    return result.rowcount


def validate_csrf_token(db: Session, session_token: str, csrf_token: str) -> bool:
    """Validate CSRF token for a session."""
    if not session_token or not csrf_token:
        return False

    session = get_session(db, session_token)
    if not session:
        return False

    return _verify_token(csrf_token, session.csrf_token_hash)


def cleanup_expired_sessions(db: Session) -> int:
    """Remove expired and revoked sessions. Returns count of removed sessions."""
    now = datetime.now(timezone.utc)
    result = db.execute(
        delete(SessionModel).where(
            (SessionModel.expires_at < now) | (SessionModel.revoked == True)  # noqa: E712
        )
    )
    db.commit()
    return result.rowcount


def _normalize_origin(origin: str) -> tuple[str, str, int | None]:
    """
    Normalize an origin URL for comparison.
    Returns (scheme, hostname, port) where port is None for default ports.
    """
    parsed = urlparse(origin)
    scheme = parsed.scheme.lower()
    hostname = parsed.hostname.lower() if parsed.hostname else ""
    port = parsed.port
    
    # Normalize default ports
    if port == 80 and scheme == "http":
        port = None
    elif port == 443 and scheme == "https":
        port = None
    
    return (scheme, hostname, port)


def validate_origin(request: Any, allowed_origins: list[str]) -> bool:
    """
    Validate request Origin/Referer header against allowed origins.
    
    Uses proper URL parsing to compare scheme, hostname, and port.
    Rejects malformed URLs and untrusted origins.
    """
    # Pre-compute normalized allowed origins for efficient comparison
    normalized_allowed = [_normalize_origin(origin) for origin in allowed_origins]
    
    origin = request.headers.get("origin")
    referer = request.headers.get("referer")

    # Check Origin header first
    if origin:
        try:
            norm_origin = _normalize_origin(origin)
            if norm_origin in normalized_allowed:
                return True
        except Exception:
            # Malformed origin URL
            pass
        return False

    # Fallback to Referer
    if referer:
        try:
            norm_referer = _normalize_origin(referer)
            if norm_referer in normalized_allowed:
                return True
        except Exception:
            # Malformed referer URL
            pass

    return False


class AuthService:
    """Authentication business logic."""

    def __init__(self, db: Session):
        self.db = db

    def register(
        self,
        full_name: str,
        email: str,
        password: str,
        consent_accepted: bool,
    ) -> tuple[Parent, str, str]:
        """Register a new parent account."""
        # Normalize email
        email = email.strip().lower()

        # Validate consent
        if not consent_accepted:
            raise ValueError("Consent must be accepted")

        # Check if email already exists
        existing = self.db.execute(
            select(Parent).where(Parent.email == email)
        ).scalar_one_or_none()
        if existing:
            raise ValueError("Email already registered")

        # Hash password
        password_hash = hash_password(password)

        # Create parent
        parent_id = secrets.token_urlsafe(24)
        parent = Parent(
            id=parent_id,
            email=email,
            password_hash=password_hash,
            full_name=full_name.strip(),
            role="parent",
            is_active=True,
            consent_accepted_at=datetime.now(timezone.utc),
        )
        self.db.add(parent)
        self.db.flush()

        # Create session
        session_token, csrf_token, _ = create_session(self.db, parent.id)

        # Audit log
        audit = AuditLog(
            parent_id=parent.id,
            actor=f"Phụ huynh ({parent.full_name})",
            action="register",
            target_type="parent",
            target_id=parent.id,
            old_value="Tài khoản mới",
            new_value=f"Đăng ký thành công & xác nhận đồng thuận Nghị định 13/2023",
            ip_address="127.0.0.1",
        )
        self.db.add(audit)

        self.db.commit()
        self.db.refresh(parent)

        return parent, session_token, csrf_token

    def login(
        self,
        email: str,
        password: str,
        totp_code: str | None = None,
    ) -> tuple[Parent, str, str]:
        """Authenticate parent and create session."""
        email = email.strip().lower()

        # Find parent
        parent = self.db.execute(
            select(Parent).where(Parent.email == email)
        ).scalar_one_or_none()

        # Check account exists and is active
        if not parent or not parent.is_active:
            # Don't reveal if account exists
            raise ValueError("Invalid credentials")

        # Check if account is locked
        if parent.locked_until and parent.locked_until > datetime.now(timezone.utc):
            raise ValueError("Account locked")

        # Verify password (always run to prevent timing attacks)
        password_valid = verify_password(password, parent.password_hash)

        if not password_valid:
            # Increment failed attempts
            parent.failed_login_attempts += 1
            if parent.failed_login_attempts >= MAX_FAILED_ATTEMPTS:
                parent.locked_until = datetime.now(timezone.utc) + timedelta(seconds=LOCKOUT_DURATION_SECONDS)
            self.db.commit()
            raise ValueError("Invalid credentials")

        # Check TOTP if 2FA is enabled on this account
        if parent.totp_enabled:
            from backend.app.core.crypto import decrypt_sensitive
            from backend.app.services.totp import (
                verify_and_consume_recovery_code,
                verify_totp_code,
            )

            def _record_totp_failure(msg: str) -> None:
                parent.failed_login_attempts += 1
                if parent.failed_login_attempts >= MAX_FAILED_ATTEMPTS:
                    parent.locked_until = datetime.now(timezone.utc) + timedelta(
                        seconds=LOCKOUT_DURATION_SECONDS
                    )
                self.db.commit()
                raise ValueError(msg)

            cleaned_code = (totp_code or "").strip()
            if not cleaned_code:
                _record_totp_failure("TOTP code required")

            if not parent.totp_secret_encrypted:
                _record_totp_failure("Invalid TOTP code")

            secret = decrypt_sensitive(parent.totp_secret_encrypted)
            matched_step = verify_totp_code(
                secret,
                cleaned_code,
                last_used_step=parent.totp_last_used_step,
            )
            if matched_step is not None:
                parent.totp_last_used_step = matched_step
            else:
                ok_recovery, updated_hashes_json = verify_and_consume_recovery_code(
                    cleaned_code,
                    parent.totp_recovery_codes_hash_json,
                )
                if ok_recovery:
                    parent.totp_recovery_codes_hash_json = updated_hashes_json
                    recovery_audit = AuditLog(
                        parent_id=parent.id,
                        actor=f"Phụ huynh ({parent.full_name})",
                        action="totp_recovery_used",
                        target_type="parent",
                        target_id=parent.id,
                        old_value="TOTP recovery code",
                        new_value="Sử dụng mã khôi phục 2FA (đã tiêu thụ 1 mã)",
                        ip_address="127.0.0.1",
                    )
                    self.db.add(recovery_audit)
                else:
                    _record_totp_failure("Invalid TOTP code")

        # Reset failed attempts on successful login
        parent.failed_login_attempts = 0
        parent.locked_until = None

        # Create session
        session_token, csrf_token, _ = create_session(self.db, parent.id)

        # Audit log
        audit = AuditLog(
            parent_id=parent.id,
            actor=f"Phụ huynh ({parent.full_name})",
            action="login",
            target_type="parent",
            target_id=parent.id,
            old_value="Chưa đăng nhập",
            new_value="Đăng nhập phiên mới (12 giờ)",
            ip_address="127.0.0.1",
        )
        self.db.add(audit)

        self.db.commit()
        self.db.refresh(parent)

        return parent, session_token, csrf_token

    def logout(self, session_token: str, parent_id: str | None = None) -> bool:
        """Logout and revoke session."""
        if not session_token:
            return False

        # Get session to verify it exists and get user_id for audit
        session = get_session(self.db, session_token)
        if not session:
            return False

        # Audit log if parent_id available
        if parent_id:
            parent = self.db.get(Parent, parent_id)
            if parent:
                audit = AuditLog(
                    parent_id=parent.id,
                    actor=f"Phụ huynh ({parent.full_name})",
                    action="logout",
                    target_type="parent",
                    target_id=parent.id,
                    old_value="Phiên đang hoạt động",
                    new_value="Đăng xuất & hủy phiên",
                    ip_address="127.0.0.1",
                )
                self.db.add(audit)
                self.db.commit()

        return revoke_session(self.db, session_token)

    def get_current_user(self, session_token: str) -> Parent | None:
        """Get parent from session token if active."""
        session = get_session(self.db, session_token)
        if not session:
            return None

        parent = self.db.get(Parent, session.user_id)
        if not parent or not parent.is_active:
            return None
        return parent


def get_session_token_from_cookie(request_cookies: dict[str, str]) -> str | None:
    """Extract session token from request cookies."""
    return request_cookies.get(SESSION_COOKIE_NAME)


def get_csrf_token_from_header(request_headers: dict[str, str]) -> str | None:
    """Extract CSRF token from request headers."""
    return request_headers.get("x-csrf-token") or request_headers.get("X-CSRF-Token")


def get_current_parent(db: Session, session_token: str) -> Parent | None:
    """Get parent from session token (module-level function for dependencies)."""
    session = get_session(db, session_token)
    if not session:
        return None

    parent = db.get(Parent, session.user_id)
    if not parent or not parent.is_active:
        return None
    return parent