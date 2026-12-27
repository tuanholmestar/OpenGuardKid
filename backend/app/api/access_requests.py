"""Access request API routes (child-initiated override / extra-time requests)."""

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any
import secrets

from backend.app.core.database import get_db
from backend.app.models import AccessRequest, Child, Device, Parent
from backend.app.api.deps import get_current_device
from backend.app.api.auth import get_current_parent, require_csrf
from backend.app.services.ownership import get_child_for_actor, OwnershipError
from backend.app.services.audit_log import create_audit_log
from backend.app.schemas.audit_log import AuditAction

router = APIRouter(prefix="/access-requests", tags=["Access Requests"])

AuthTuple = tuple["AuthService", "Parent"]


@router.get(
    "",
    summary="List access requests for the authenticated parent's children",
)
def list_access_requests(
    child_id: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    _, parent = auth

    if getattr(parent, "role", "parent") == "child-view":
        assigned = parent.child_view_child_id
        if not assigned:
            return {"total": 0, "page": page, "page_size": page_size, "requests": []}
        if child_id is not None and child_id != assigned:
            raise HTTPException(status_code=404, detail="Child not found")
        query = select(AccessRequest).where(AccessRequest.child_id == assigned)
        count_query = select(func.count(AccessRequest.id)).where(AccessRequest.child_id == assigned)
    else:
        query = select(AccessRequest).join(Child, AccessRequest.child_id == Child.id).where(Child.parent_id == parent.id)
        count_query = select(func.count(AccessRequest.id)).join(Child, AccessRequest.child_id == Child.id).where(Child.parent_id == parent.id)

        if child_id:
            try:
                get_child_for_actor(db, child_id, parent)
            except OwnershipError:
                raise HTTPException(status_code=404, detail="Child not found")
            query = query.where(AccessRequest.child_id == child_id)
            count_query = count_query.where(AccessRequest.child_id == child_id)

    if status:
        query = query.where(AccessRequest.status == status)
        count_query = count_query.where(AccessRequest.status == status)

    query = query.order_by(AccessRequest.created_at.desc())
    query = query.offset((page - 1) * page_size).limit(page_size)

    rows = db.execute(query).scalars().all()
    total = db.execute(count_query).scalar() or 0

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "requests": [
            {
                "id": r.id,
                "child_id": r.child_id,
                "device_id": r.device_id,
                "request_type": r.request_type,
                "requested_value": r.requested_value,
                "reason": r.reason,
                "status": r.status,
                "parent_reply": r.parent_reply,
                "handled_by": r.handled_by,
                "created_at": r.created_at.isoformat() if r.created_at else None,
                "resolved_at": r.resolved_at.isoformat() if r.resolved_at else None,
            }
            for r in rows
        ],
    }


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Create an access request (Agent / child device)",
)
def create_access_request(
    request: Request,
    child_id: str = Query(..., description="Child ID"),
    device_id: str = Query(..., description="Device ID"),
    request_type: str = Query(..., pattern="^(extra_time|false_positive)$"),
    requested_value: str = Query(..., min_length=1, max_length=120),
    reason: str = Query(..., min_length=1, max_length=500),
    device: Device = Depends(get_current_device),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Create an access request. Device must belong to the child.

    The authenticated device (resolved from the Bearer device token) is the
    source of truth for device identity. The client-supplied ``device_id`` is
    only accepted if it matches the authenticated device, and the persisted
    record always references ``device.id`` — never an untrusted identifier.
    """
    # Reject a client-supplied device_id that does not match the authenticated device.
    if device_id != device.id:
        raise HTTPException(
            status_code=403,
            detail="Device ID does not match authenticated device",
        )

    # The authenticated device must belong to the specified child.
    if device.child_id != child_id:
        raise HTTPException(status_code=403, detail="Device does not belong to the specified child")

    # Verify child exists.
    child = db.get(Child, child_id)
    if not child:
        raise HTTPException(status_code=404, detail="Child not found")

    access_request = AccessRequest(
        id=secrets.token_urlsafe(24),
        child_id=child_id,
        device_id=device.id,
        request_type=request_type,
        requested_value=requested_value,
        reason=reason,
        status="pending",
    )
    db.add(access_request)
    db.commit()
    db.refresh(access_request)

    # Audit log
    class MockRequest:
        headers = {}
        client = type("obj", (object,), {"host": "agent"})()

    create_audit_log(
        db, MockRequest(), child.parent_id,
        action="access_request_created",
        target_type="access_request",
        target_id=access_request.id,
        child_id=child_id,
        new_value={"request_id": access_request.id, "type": request_type, "status": "pending"},
    )

    return {
        "id": access_request.id,
        "child_id": access_request.child_id,
        "device_id": access_request.device_id,
        "request_type": access_request.request_type,
        "requested_value": access_request.requested_value,
        "reason": access_request.reason,
        "status": access_request.status,
        "created_at": access_request.created_at.isoformat() if access_request.created_at else None,
    }


@router.patch(
    "/{request_id}",
    summary="Approve or reject an access request (Parent)",
    dependencies=[Depends(require_csrf)],
)
def resolve_access_request(
    request: Request,
    request_id: str,
    status: str = Query(..., pattern="^(approved|rejected)$"),
    parent_reply: Optional[str] = Query(default=None, max_length=500),
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Approve or reject an access request. Parent must own the child."""
    _, parent = auth

    access_request = db.execute(
        select(AccessRequest)
        .join(Child, AccessRequest.child_id == Child.id)
        .where(AccessRequest.id == request_id, Child.parent_id == parent.id)
    ).scalar_one_or_none()

    if not access_request:
        raise HTTPException(status_code=404, detail="Access request not found")

    if access_request.status != "pending":
        raise HTTPException(status_code=422, detail="Request already resolved")

    old_status = access_request.status
    access_request.status = status
    access_request.parent_reply = parent_reply
    access_request.resolved_at = datetime.now(timezone.utc)
    access_request.handled_by = parent.id

    db.commit()
    db.refresh(access_request)

    # Audit log
    create_audit_log(
        db, request, parent.id,
        action="access_request_resolved",
        target_type="access_request",
        target_id=access_request.id,
        child_id=access_request.child_id,
        old_value={"status": old_status},
        new_value={"status": status, "parent_reply": parent_reply},
    )

    return {
        "id": access_request.id,
        "status": access_request.status,
        "parent_reply": access_request.parent_reply,
        "resolved_at": access_request.resolved_at.isoformat() if access_request.resolved_at else None,
        "handled_by": access_request.handled_by,
    }


@router.get(
    "/device/status",
    summary="List access requests for the authenticated device (Agent)",
)
def list_my_access_requests(
    status: Optional[str] = Query(default=None, pattern="^(pending|approved|rejected)$"),
    device: Device = Depends(get_current_device),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Return access requests owned by the authenticated device.

    The device is derived from the Bearer token (never a client-supplied
    ``device_id``), so an agent can only ever observe its own requests. The
    response is intentionally minimal: no parent identifiers or internal
    ownership fields. Used by the Agent to poll resolution status and surface
    approvals/rejections on the tray.
    """
    query = select(AccessRequest).where(AccessRequest.device_id == device.id)
    if status:
        query = query.where(AccessRequest.status == status)
    query = query.order_by(AccessRequest.created_at.desc()).limit(50)
    rows = db.execute(query).scalars().all()

    return {
        "requests": [
            {
                "id": r.id,
                "request_type": r.request_type,
                "requested_value": r.requested_value,
                "status": r.status,
                "parent_reply": r.parent_reply,
                "created_at": r.created_at.isoformat() if r.created_at else None,
                "resolved_at": r.resolved_at.isoformat() if r.resolved_at else None,
            }
            for r in rows
        ]
    }
