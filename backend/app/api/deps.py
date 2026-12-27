"""FastAPI dependencies for ownership validation and device authentication."""

from fastapi import Depends, Header, HTTPException
from datetime import datetime, timezone
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.models import Child, Device, Parent
from backend.app.services.auth import (
    get_current_parent,
    get_session_token_from_cookie,
    validate_csrf_token,
    cleanup_expired_sessions,
    validate_origin,
    _hash_token,
)
from backend.app.services.ownership import (
    get_child_for_parent,
    get_device_for_parent,
    OwnershipError,
)
from backend.app.core.config import ALLOWED_ORIGINS


def require_roles(*allowed_roles: str):
    """Create a dependency that rejects authenticated users outside allowed roles."""
    def dependency(auth: tuple = Depends(get_current_parent)) -> tuple:
        parent = auth[1]
        role = getattr(parent, "role", "parent")
        if role not in allowed_roles:
            raise HTTPException(status_code=403, detail="Insufficient role")
        return auth
    return dependency


async def require_child_access(
    child_id: str,
    auth: tuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> tuple:
    """
    Dependency to verify child belongs to authenticated parent.
    
    Usage in route:
        @router.get("/children/{child_id}")
        async def get_child(child_id: str, child_auth = Depends(require_child_access)):
            child = child_auth[1]  # (parent, child)
            ...
    
    Returns:
        Tuple of (parent, child) for use in endpoint
        
    Raises:
        HTTPException 404: If child not found or not owned by parent
    """
    parent = auth[1]

    role = getattr(parent, "role", "parent")
    if role == "child-view":
        if parent.child_view_child_id != child_id:
            raise HTTPException(status_code=403, detail="Child view is restricted to its assigned child")
        child = db.get(Child, child_id)
        if child is None:
            raise HTTPException(status_code=404, detail="Child not found")
        return (parent, child)
    if role == "admin":
        child = db.get(Child, child_id)
        if child is None:
            raise HTTPException(status_code=404, detail="Child not found")
        # Admin does not bypass ownership: must own the child
        if child.parent_id != parent.id:
            raise HTTPException(status_code=404, detail="Child not found")
        return (parent, child)

    try:
        child = get_child_for_parent(db, child_id, parent.id)
    except Exception as e:
        if "not found or access denied" in str(e):
            raise HTTPException(status_code=404, detail="Child not found")
        raise
    
    return (parent, child)


async def require_device_access(
    device_id: str,
    auth: tuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> tuple:
    """
    Dependency to verify device belongs to authenticated parent (through child).
    
    Usage in route:
        @router.get("/devices/{device_id}")
        async def get_device(device_id: str, device_auth = Depends(require_device_access)):
            device = device_auth[1]  # (parent, device)
            ...
    
    Returns:
        Tuple of (parent, device) for use in endpoint
        
    Raises:
        HTTPException 404: If device not found or not owned by parent
    """
    parent = auth[1]

    role = getattr(parent, "role", "parent")
    if role == "child-view":
        device = db.get(Device, device_id)
        if device is None or device.child_id != parent.child_view_child_id:
            raise HTTPException(status_code=404, detail="Device not found")
        return (parent, device)
    if role == "admin":
        device = db.get(Device, device_id)
        if device is None:
            raise HTTPException(status_code=404, detail="Device not found")
        # Admin does not bypass ownership: must own the device through its child
        child = db.get(Child, device.child_id)
        if child is None or child.parent_id != parent.id:
            raise HTTPException(status_code=404, detail="Device not found")
        return (parent, device)

    try:
        device = get_device_for_parent(db, device_id, parent.id)
    except Exception as e:
        if "not found or access denied" in str(e):
            raise HTTPException(status_code=404, detail="Device not found")
        raise
    
    return (parent, device)


async def get_current_device(
    authorization: str = Header(None, alias="Authorization"),
    db: Session = Depends(get_db),
) -> Device:
    """
    Dependency to get current authenticated device via Bearer token.
    
    Usage in route:
        @router.post("/heartbeat")
        async def heartbeat(device: Device = Depends(get_current_device)):
            ...
    
    Returns:
        Device object if token is valid
        
    Raises:
        HTTPException 401: If token is missing, invalid, or device not found
        HTTPException 403: If device is revoked/disabled
    """
    if not authorization:
        raise HTTPException(status_code=401, detail="Authorization header required")
    
    # Parse Bearer token
    parts = authorization.split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise HTTPException(status_code=401, detail="Invalid authorization format")
    
    device_token = parts[1]
    if not device_token:
        raise HTTPException(status_code=401, detail="Device token required")
    
    # Find device by token hash
    token_hash = _hash_token(device_token)
    device = db.execute(
        select(Device).where(Device.device_token_hash == token_hash)
    ).scalar_one_or_none()
    
    if not device:
        raise HTTPException(status_code=401, detail="Invalid device token")
    
    # Reject revoked / deactivated devices
    if not device.is_active:
        raise HTTPException(status_code=401, detail="Device revoked or deactivated")
    if device.access_token_expires_at is not None:
        expires_at = device.access_token_expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) >= expires_at:
            raise HTTPException(status_code=401, detail="Device access token expired")
    
    return device
