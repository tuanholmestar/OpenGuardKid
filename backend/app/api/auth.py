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
from backend.app.core.database import get_db
from backend.app.schemas.auth import (
    AuthLoginRequest,
    AuthLogoutRequest,
    AuthRegisterRequest,
    AuthMeResponse,
    AuthResponse,
)
from backend.app.services.auth import (
    AuthService,
    get_session_token_from_cookie,
    get_csrf_token_from_header,
    validate_csrf_token,
    cleanup_expired_sessions,
    validate_origin,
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

    if not parent:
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
    
    # For authenticated requests, also require CSRF token
    if session_token:
        auth_service = AuthService(db)
        parent = auth_service.get_current_user(session_token)
        if parent and getattr(parent, "role", "parent") == "child-view":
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
            raise HTTPException(status_code=422, detail=error_msg)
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
