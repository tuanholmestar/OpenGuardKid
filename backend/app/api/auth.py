"""Authentication API routes."""

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Request, Response
from sqlalchemy.orm import Session

from backend.app.core.config import (
    ALLOWED_ORIGINS,
    CSRF_COOKIE_NAME,
    IS_PRODUCTION,
    SESSION_COOKIE_NAME,
    SESSION_COOKIE_HTTPONLY,
    SESSION_COOKIE_SAMESITE,
    SESSION_COOKIE_SECURE,
)
from backend.app.core.crypto import decrypt_sensitive, encrypt_sensitive
from backend.app.core.database import get_db
from backend.app.schemas.audit_log import AuditAction
from backend.app.schemas.auth import (
    AuthLoginRequest,
    AuthLogoutRequest,
    AuthRegisterRequest,
    AuthMeResponse,
    AuthResponse,
    TotpDisableRequest,
    TotpDisableResponse,
    TotpEnrollResponse,
    TotpStatusResponse,
    TotpVerifyRequest,
    TotpVerifyResponse,
)
from backend.app.services.audit_log import create_audit_log
from backend.app.services.auth import (
    AuthService,
    get_session_token_from_cookie,
    get_csrf_token_from_header,
    validate_csrf_token,
    cleanup_expired_sessions,
    validate_origin,
    verify_password,
)
from backend.app.services.totp import (
    build_otpauth_uri,
    count_remaining_recovery_codes,
    generate_recovery_codes,
    generate_totp_secret,
    hash_recovery_codes_json,
    verify_and_consume_recovery_code,
    verify_totp_code,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _cookie_settings() -> dict:
    """Get cookie settings based on environment."""
    return {
        "httponly": SESSION_COOKIE_HTTPONLY,
        "secure": SESSION_COOKIE_SECURE,
        "samesite": SESSION_COOKIE_SAMESITE,
        "max_age": 12 * 60 * 60,  # 12 hours
        "path": "/",
    }


def _csrf_cookie_settings() -> dict:
    """Get CSRF cookie settings (NOT HttpOnly so frontend can read it)."""
    from backend.app.core.config import CSRF_COOKIE_HTTPONLY, CSRF_COOKIE_SECURE, CSRF_COOKIE_SAMESITE
    return {
        "httponly": CSRF_COOKIE_HTTPONLY,
        "secure": CSRF_COOKIE_SECURE,
        "samesite": CSRF_COOKIE_SAMESITE,
        "max_age": 12 * 60 * 60,  # 12 hours
        "path": "/",
    }


def set_auth_cookies(response: Response, session_token: str, csrf_token: str) -> None:
    """Set authentication cookies on response."""
    cookie_opts = _cookie_settings()
    csrf_opts = _csrf_cookie_settings()
    response.set_cookie(SESSION_COOKIE_NAME, session_token, **cookie_opts)
    response.set_cookie(CSRF_COOKIE_NAME, csrf_token, **csrf_opts)


def clear_auth_cookies(response: Response) -> None:
    """Clear authentication cookies."""
    response.delete_cookie(SESSION_COOKIE_NAME, path="/")
    response.delete_cookie(CSRF_COOKIE_NAME, path="/")


def get_current_parent(
    request: Request,
    session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    db: Session = Depends(get_db),
) -> tuple[AuthService, "Parent"]:
    """Dependency to get current authenticated parent."""
    from backend.app.models import Parent

    cleanup_expired_sessions(db)

    if not session_token:
        raise HTTPException(status_code=401, detail="Not authenticated")

    auth_service = AuthService(db)
    parent = auth_service.get_current_user(session_token)

    if not parent or not parent.is_active:
        raise HTTPException(status_code=401, detail="Invalid or expired session")

    return auth_service, parent


def require_csrf_allow_child_view(
    request: Request,
    session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    csrf_token: str | None = Header(default=None, alias="X-CSRF-Token"),
    db: Session = Depends(get_db),
) -> None:
    """Validate Origin and CSRF double-submit token without blocking child-view logout."""
    # Check Origin/Referer for additional CSRF protection
    from backend.app.core.config import ALLOWED_ORIGINS
    if not validate_origin(request, ALLOWED_ORIGINS):
        raise HTTPException(status_code=403, detail="Invalid origin")

    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        if not session_token or not csrf_token:
            raise HTTPException(status_code=403, detail="CSRF token required")

        if not validate_csrf_token(db, session_token, csrf_token):
            raise HTTPException(status_code=403, detail="Invalid CSRF token")


def require_csrf(
    request: Request,
    session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    csrf_token: str | None = Header(default=None, alias="X-CSRF-Token"),
    db: Session = Depends(get_db),
) -> None:
    """Dependency to validate CSRF token and Origin for mutating requests."""
    if session_token:
        auth_service = AuthService(db)
        parent = auth_service.get_current_user(session_token)
        if parent and getattr(parent, "role", "parent") == "child-view":
            raise HTTPException(status_code=403, detail="Child view cannot modify data")
    require_csrf_allow_child_view(
        request=request,
        session_token=session_token,
        csrf_token=csrf_token,
        db=db,
    )


def require_csrf_or_origin(
    request: Request,
    session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    csrf_token: str | None = Header(default=None, alias="X-CSRF-Token"),
    db: Session = Depends(get_db),
) -> None:
    """Dependency to validate CSRF token OR Origin for mutating requests.
    
    This allows login/register from cross-origin (e.g., Dashboard on different port)
    while still protecting authenticated endpoints.
    """
    from backend.app.core.config import ALLOWED_ORIGINS
    
    # Always validate Origin for mutating requests
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        if not validate_origin(request, ALLOWED_ORIGINS):
            raise HTTPException(status_code=403, detail="Invalid origin")
    
    # Only enforce session CSRF when the browser actually holds a valid active session.
    # Stale, expired, or revoked HttpOnly ogk_session cookies (which JS cannot clear)
    # must not permanently lock users out of /auth/login or /auth/register; Origin
    # validation above still protects unauthenticated login/register requests.
    if session_token:
        auth_service = AuthService(db)
        parent = auth_service.get_current_user(session_token)
        if parent is not None:
            if getattr(parent, "role", "parent") == "child-view":
                raise HTTPException(status_code=403, detail="Child view cannot modify data")
            if not csrf_token:
                raise HTTPException(status_code=403, detail="CSRF token required")
            if not validate_csrf_token(db, session_token, csrf_token):
                raise HTTPException(status_code=403, detail="Invalid CSRF token")


@router.post(
    "/register",
    response_model=AuthResponse,
    status_code=201,
    summary="Register new parent account",
    dependencies=[Depends(require_csrf_or_origin)],
)
def register(
    response: Response,
    data: AuthRegisterRequest,
    db: Session = Depends(get_db),
) -> AuthResponse:
    """Register a new parent account."""
    if data.password != data.confirm_password:
        raise HTTPException(status_code=422, detail="Passwords do not match")

    auth_service = AuthService(db)

    try:
        parent, session_token, csrf_token = auth_service.register(
            full_name=data.full_name,
            email=data.email,
            password=data.password,
            consent_accepted=data.consent_accepted,
        )
    except ValueError as e:
        error_msg = str(e)
        if "consent" in error_msg.lower():
            raise HTTPException(status_code=422, detail=error_msg)
        elif "email" in error_msg.lower() and "registered" in error_msg.lower():
            raise HTTPException(status_code=409, detail=error_msg)
        else:
            raise HTTPException(status_code=422, detail=error_msg)

    set_auth_cookies(response, session_token, csrf_token)

    return AuthResponse(
        user=parent,
        state={},  # Dashboard state - populated by frontend after auth
    )


@router.post(
    "/login",
    response_model=AuthResponse,
    summary="Login parent account",
    dependencies=[Depends(require_csrf_or_origin)],
)
def login(
    request: Request,
    response: Response,
    data: AuthLoginRequest,
    db: Session = Depends(get_db),
) -> AuthResponse:
    """Login with email and password."""
    from backend.app.core.client_ip import resolve_client_ip
    from backend.app.core.config import TRUSTED_PROXY_CIDRS, TRUSTED_PROXY_COUNT
    from backend.app.services.login_rate_limit import check_and_increment

    client_ip = resolve_client_ip(request, TRUSTED_PROXY_CIDRS, TRUSTED_PROXY_COUNT)
    allowed, retry_after = check_and_increment(db, client_ip)
    if not allowed:
        raise HTTPException(status_code=429, detail="Too many login attempts", headers={"Retry-After": str(retry_after)})
    db.commit()

    auth_service = AuthService(db)

    try:
        parent, session_token, csrf_token = auth_service.login(
            email=data.email,
            password=data.password,
            totp_code=data.totp_code,
        )
    except ValueError as e:
        error_msg = str(e)
        if "locked" in error_msg.lower() or "khóa" in error_msg.lower():
            raise HTTPException(status_code=429, detail=error_msg)
        elif "totp" in error_msg.lower() or "2 yếu tố" in error_msg.lower():
            raise HTTPException(status_code=401, detail=error_msg)
        elif "consent" in error_msg.lower():
            raise HTTPException(status_code=422, detail=error_msg)
        else:
            raise HTTPException(status_code=401, detail="Invalid credentials")

    set_auth_cookies(response, session_token, csrf_token)

    return AuthResponse(
        user=parent,
        state={},  # Dashboard state - populated by frontend after auth
    )


@router.post(
    "/logout",
    summary="Logout current session",
    dependencies=[Depends(require_csrf_allow_child_view)],
)
def logout(
    response: Response,
    session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    """Logout and clear session."""
    auth_service = AuthService(db)

    # Get parent_id from session before deleting
    parent_id = None
    if session_token:
        from backend.app.services.auth import get_session
        session = get_session(db, session_token)
        if session:
            parent_id = session.user_id

    auth_service.logout(session_token or "", parent_id)
    clear_auth_cookies(response)

    return {"ok": True}


@router.get(
    "/me",
    response_model=AuthMeResponse,
    summary="Get current authenticated parent",
)
def get_me(
    auth: tuple[AuthService, "Parent"] = Depends(get_current_parent),
) -> AuthMeResponse:
    """Get current authenticated parent information."""
    _, parent = auth
    return AuthMeResponse(user=parent)


def _require_parent_or_admin_for_2fa(parent: "Parent") -> None:
    if getattr(parent, "role", "parent") not in ("parent", "admin"):
        raise HTTPException(
            status_code=403,
            detail="Only parent or admin accounts can manage 2FA",
        )


@router.get(
    "/2fa/status",
    response_model=TotpStatusResponse,
    summary="Get TOTP 2FA status for current authenticated user",
)
def get_2fa_status(
    auth: tuple[AuthService, "Parent"] = Depends(get_current_parent),
) -> TotpStatusResponse:
    """Return whether 2FA is enabled and how many recovery codes remain."""
    _, parent = auth
    remaining = (
        count_remaining_recovery_codes(parent.totp_recovery_codes_hash_json)
        if parent.totp_enabled
        else 0
    )
    return TotpStatusResponse(
        enabled=bool(parent.totp_enabled),
        recovery_codes_remaining=remaining,
    )


@router.post(
    "/2fa/enroll",
    response_model=TotpEnrollResponse,
    summary="Begin RFC 6238 TOTP 2FA enrollment (Parent/Admin)",
    dependencies=[Depends(require_csrf)],
)
def enroll_2fa(
    auth: tuple[AuthService, "Parent"] = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> TotpEnrollResponse:
    """Generate a new TOTP secret encrypted at rest; remains disabled until verified."""
    _, parent = auth
    _require_parent_or_admin_for_2fa(parent)

    if parent.totp_enabled:
        raise HTTPException(
            status_code=409,
            detail="2FA is already enabled; disable it before re-enrolling",
        )

    secret = generate_totp_secret()
    otpauth_uri = build_otpauth_uri(secret, parent.email)
    parent.totp_secret_encrypted = encrypt_sensitive(secret)
    parent.totp_enabled = False
    parent.totp_recovery_codes_hash_json = None
    parent.totp_last_used_step = None
    db.commit()

    return TotpEnrollResponse(secret=secret, otpauth_uri=otpauth_uri)


@router.post(
    "/2fa/verify",
    response_model=TotpVerifyResponse,
    summary="Verify TOTP code to activate 2FA and issue 8 single-use recovery codes",
    dependencies=[Depends(require_csrf)],
)
def verify_2fa(
    request: Request,
    data: TotpVerifyRequest,
    auth: tuple[AuthService, "Parent"] = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> TotpVerifyResponse:
    """Confirm enrollment with a valid 6-digit TOTP code and enable 2FA."""
    _, parent = auth
    _require_parent_or_admin_for_2fa(parent)

    if parent.totp_enabled:
        raise HTTPException(status_code=409, detail="2FA is already enabled")
    if not parent.totp_secret_encrypted:
        raise HTTPException(status_code=422, detail="2FA enrollment has not been started")

    secret = decrypt_sensitive(parent.totp_secret_encrypted)
    matched_step = verify_totp_code(
        secret,
        data.code,
        last_used_step=parent.totp_last_used_step,
    )
    if matched_step is None:
        raise HTTPException(status_code=401, detail="Invalid TOTP code")

    recovery_codes = generate_recovery_codes(8)
    parent.totp_enabled = True
    parent.totp_last_used_step = matched_step
    parent.totp_recovery_codes_hash_json = hash_recovery_codes_json(recovery_codes)

    create_audit_log(
        db,
        request,
        parent.id,
        action=AuditAction.TOTP_ENABLED,
        target_type="parent",
        target_id=parent.id,
        old_value={"totp_enabled": False},
        new_value={"totp_enabled": True, "recovery_codes_count": len(recovery_codes)},
    )
    db.commit()

    return TotpVerifyResponse(enabled=True, recovery_codes=recovery_codes)


@router.post(
    "/2fa/disable",
    response_model=TotpDisableResponse,
    summary="Disable TOTP 2FA (requires current password and valid TOTP or recovery code)",
    dependencies=[Depends(require_csrf)],
)
def disable_2fa(
    request: Request,
    data: TotpDisableRequest,
    auth: tuple[AuthService, "Parent"] = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> TotpDisableResponse:
    """Disable 2FA after verifying current password and a valid TOTP or recovery code."""
    _, parent = auth
    _require_parent_or_admin_for_2fa(parent)

    if not parent.totp_enabled or not parent.totp_secret_encrypted:
        raise HTTPException(status_code=409, detail="2FA is not enabled")

    if not verify_password(data.password, parent.password_hash):
        raise HTTPException(status_code=401, detail="Invalid password")

    secret = decrypt_sensitive(parent.totp_secret_encrypted)
    matched_step = verify_totp_code(
        secret,
        data.code,
        last_used_step=parent.totp_last_used_step,
    )
    if matched_step is None:
        ok_recovery, _ = verify_and_consume_recovery_code(
            data.code,
            parent.totp_recovery_codes_hash_json,
        )
        if not ok_recovery:
            raise HTTPException(status_code=401, detail="Invalid TOTP or recovery code")

    parent.totp_enabled = False
    parent.totp_secret_encrypted = None
    parent.totp_recovery_codes_hash_json = None
    parent.totp_last_used_step = None

    create_audit_log(
        db,
        request,
        parent.id,
        action=AuditAction.TOTP_DISABLED,
        target_type="parent",
        target_id=parent.id,
        old_value={"totp_enabled": True},
        new_value={"totp_enabled": False},
    )
    db.commit()

    return TotpDisableResponse(enabled=False)
