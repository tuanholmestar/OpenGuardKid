"""Self-service Parent password recovery CLI for small self-hosted family deployments.

Usage:
    python -m backend.scripts.reset_password --email parent@example.com --password "NewStrongPassword123!"
    python -m backend.scripts.reset_password --email parent@example.com --password "NewStrongPassword123!" --database-url sqlite:///path/to/db

Security note:
    - Validates password length (>= 10 and <= 128 chars, matching `auth.py` policy).
    - Hashes password with Argon2id via `backend.app.services.auth.hash_password`.
    - Clears account lockout (`failed_login_attempts = 0`, `locked_until = None`).
    - Deletes/revokes all active sessions for that parent.
    - Writes an immutable `AuditLog` entry (`action="password_reset_cli"`), encrypting
      structured details when `OGK_AES_GCM_KEY` is configured and never logging the password.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, Optional

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import create_engine, delete, event, func, select
from sqlalchemy.orm import Session

from backend.app.core.config import DATABASE_PATH, SQLITE_BUSY_TIMEOUT_MS
from backend.app.core.crypto import EncryptionKeyError
import backend.app.models  # noqa: F401 - register all ORM models
from backend.app.models import AuditLog, Parent, Session as SessionModel
from backend.app.services.audit_log import create_audit_log
from backend.app.services.auth import hash_password

MIN_PASSWORD_LENGTH = 10
MAX_PASSWORD_LENGTH = 128


class _CliClientStub:
    host = "127.0.0.1"


class _CliRequestStub:
    """Minimal request stub for `create_audit_log` IP resolution in CLI context."""

    headers: dict[str, str] = {}
    client = _CliClientStub()


class PasswordValidationError(ValueError):
    """Raised when the supplied email or new password violates policy."""


class ParentNotFoundError(LookupError):
    """Raised when no parent account matches the given email address."""


def validate_new_password(password: str) -> None:
    """Validate password strength matching `AuthRegisterRequest` policy."""
    if not isinstance(password, str) or len(password) < MIN_PASSWORD_LENGTH:
        raise PasswordValidationError(
            f"Password must be at least {MIN_PASSWORD_LENGTH} characters long."
        )
    if len(password) > MAX_PASSWORD_LENGTH:
        raise PasswordValidationError(
            f"Password must be at most {MAX_PASSWORD_LENGTH} characters long."
        )


def _make_engine(database_url: str):
    connect_args = (
        {"check_same_thread": False, "timeout": SQLITE_BUSY_TIMEOUT_MS / 1000}
        if database_url.startswith("sqlite")
        else {}
    )
    eng = create_engine(database_url, connect_args=connect_args)

    if database_url.startswith("sqlite"):
        @event.listens_for(eng, "connect")
        def _set_sqlite_pragmas(dbapi_connection, _record) -> None:
            cursor = dbapi_connection.cursor()
            try:
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.execute(f"PRAGMA busy_timeout={SQLITE_BUSY_TIMEOUT_MS}")
            finally:
                cursor.close()

    return eng


def _record_password_reset_audit(
    db: Session,
    *,
    parent_id: str,
    previous_failed_attempts: int,
    was_locked: bool,
    revoked_sessions: int,
) -> AuditLog:
    """Record a secret-free `password_reset_cli` AuditLog entry."""
    old_state = {
        "failed_login_attempts": previous_failed_attempts,
        "was_locked": was_locked,
    }
    new_state = {
        "password_reset": True,
        "revoked_sessions": revoked_sessions,
        "source": "cli",
    }
    try:
        log = create_audit_log(
            db=db,
            request=_CliRequestStub(),
            parent_id=parent_id,
            action="password_reset_cli",
            target_type="parent",
            target_id=parent_id,
            old_value=old_state,
            new_value=new_state,
        )
        log.actor = "admin_cli"
        db.flush()
        return log
    except EncryptionKeyError:
        log = AuditLog(
            parent_id=parent_id,
            actor="admin_cli",
            action="password_reset_cli",
            target_type="parent",
            target_id=parent_id,
            old_value=json.dumps(old_state),
            new_value=json.dumps(new_state),
            ip_address="127.0.0.1",
        )
        db.add(log)
        db.flush()
        return log


def reset_parent_password(
    *,
    email: str,
    new_password: str,
    database_url: Optional[str] = None,
    db: Optional[Session] = None,
) -> Dict[str, Any]:
    """Reset a Parent's password, clear lockout, revoke sessions, and write an audit log.

    Commits cleanly before returning.
    """
    cleaned_email = (email or "").strip().lower()
    if not cleaned_email or "@" not in cleaned_email:
        raise PasswordValidationError("A valid email address is required.")

    validate_new_password(new_password)

    def _apply(session: Session) -> Dict[str, Any]:
        parent = session.execute(
            select(Parent).where(func.lower(Parent.email) == cleaned_email)
        ).scalar_one_or_none()
        if parent is None:
            raise ParentNotFoundError(f"Parent account not found for email '{cleaned_email}'.")

        previous_failed_attempts = int(parent.failed_login_attempts or 0)
        was_locked = bool(parent.locked_until is not None or previous_failed_attempts > 0)

        parent.password_hash = hash_password(new_password)
        parent.failed_login_attempts = 0
        parent.locked_until = None

        del_result = session.execute(
            delete(SessionModel).where(SessionModel.user_id == parent.id)
        )
        revoked_sessions = int(del_result.rowcount or 0)

        audit_entry = _record_password_reset_audit(
            session,
            parent_id=parent.id,
            previous_failed_attempts=previous_failed_attempts,
            was_locked=was_locked,
            revoked_sessions=revoked_sessions,
        )

        session.commit()
        session.refresh(parent)

        return {
            "parent_id": parent.id,
            "email": parent.email,
            "revoked_sessions": revoked_sessions,
            "was_locked": was_locked,
            "audit_log_id": audit_entry.id,
        }

    if db is not None:
        return _apply(db)

    resolved_db_url = (
        (database_url or os.getenv("DATABASE_URL", "")).strip()
        or f"sqlite:///{DATABASE_PATH.as_posix()}"
    )
    eng = _make_engine(resolved_db_url)
    try:
        with Session(eng) as session:
            return _apply(session)
    finally:
        eng.dispose()


def main(argv: Optional[list[str]] = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    parser = argparse.ArgumentParser(
        description="Reset a Parent account password for self-hosted OpenGuard Kids deployments."
    )
    parser.add_argument(
        "--email",
        required=True,
        help="Parent account email address (case-insensitive).",
    )
    parser.add_argument(
        "--password",
        required=True,
        help=f"New password (minimum {MIN_PASSWORD_LENGTH} characters).",
    )
    parser.add_argument(
        "--database-url",
        default=None,
        help="Optional SQLAlchemy DATABASE_URL override.",
    )
    args = parser.parse_args(argv)

    try:
        result = reset_parent_password(
            email=args.email,
            new_password=args.password,
            database_url=args.database_url,
        )
    except PasswordValidationError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    except ParentNotFoundError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(
        f"Password reset completed for parent '{result['email']}' "
        f"(id={result['parent_id']}, revoked_sessions={result['revoked_sessions']})."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
