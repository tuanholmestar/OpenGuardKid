"""Children API routes."""

from datetime import date, datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.models import Child, Parent
from backend.app.schemas.children import (
    ChildCreateRequest,
    ChildListResponse,
    ChildResponse,
    ChildUpdateRequest,
)
from backend.app.api.auth import get_current_parent, require_csrf
from backend.app.services.ownership import get_child_for_parent, OwnershipError
from backend.app.services.audit_log import create_audit_log
from backend.app.schemas.audit_log import AuditAction

router = APIRouter(prefix="/children", tags=["Children"])

# Type alias for the auth dependency return type
AuthTuple = tuple["AuthService", Parent]


def get_effective_bonus_today_min(child: Child, today: date | None = None) -> int:
    """Return today's effective bonus minutes for a child (resets to 0 on day rollover)."""
    if today is None:
        today = datetime.now(timezone.utc).date()
    if child.bonus_date is not None and child.bonus_date != today:
        return 0
    return int(child.bonus_today_min or 0)


def _child_to_response(child: Child) -> ChildResponse:
    """Convert Child model to ChildResponse schema."""
    today = datetime.now(timezone.utc).date()
    effective_bonus = get_effective_bonus_today_min(child, today)
    effective_bonus_date = (
        child.bonus_date.isoformat()
        if (child.bonus_date is not None and child.bonus_date == today)
        else None
    )
    return ChildResponse(
        id=child.id,
        parent_id=child.parent_id,
        name=child.name,
        age=child.age,
        bonus_today_min=effective_bonus,
        bonus_date=effective_bonus_date,
        created_at=child.created_at.isoformat() if child.created_at else None,
        updated_at=child.updated_at.isoformat() if child.updated_at else None,
    )


@router.get(
    "",
    response_model=ChildListResponse,
    summary="List children belonging to current parent",
)
def list_children(
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> ChildListResponse:
    """Get all children belonging to the authenticated parent."""
    _, parent = auth

    children = db.execute(
        select(Child).where(Child.parent_id == parent.id).order_by(Child.created_at.desc())
    ).scalars().all()

    return ChildListResponse(children=[_child_to_response(child) for child in children])


@router.post(
    "",
    response_model=ChildResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new child for current parent",
    dependencies=[Depends(require_csrf)],
)
def create_child(
    request: Request,
    data: ChildCreateRequest,
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> ChildResponse:
    """Create a new child profile for the authenticated parent."""
    _, parent = auth

    import secrets
    child_id = secrets.token_urlsafe(24)

    child = Child(
        id=child_id,
        parent_id=parent.id,
        name=data.name,
        age=data.age,
        bonus_today_min=0,
    )
    db.add(child)
    db.commit()
    db.refresh(child)

    # Audit log
    create_audit_log(
        db, request, parent.id,
        action=AuditAction.CHILD_CREATED,
        target_type="child",
        target_id=child.id,
        child_id=child.id,
        new_value={"id": child.id, "name": child.name, "age": child.age},
    )

    return _child_to_response(child)


@router.get(
    "/{child_id}",
    response_model=ChildResponse,
    summary="Get child details by ID",
)
def get_child(
    child_id: str,
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> ChildResponse:
    """Get child details. Parent must own the child."""
    auth_service, parent = auth

    try:
        child = get_child_for_parent(db, child_id, parent.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Child not found")

    return _child_to_response(child)


@router.patch(
    "/{child_id}",
    response_model=ChildResponse,
    summary="Update child information",
    dependencies=[Depends(require_csrf)],
)
def update_child(
    request: Request,
    child_id: str,
    data: ChildUpdateRequest,
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> ChildResponse:
    """Update child information. Parent must own the child."""
    auth_service, parent = auth

    try:
        child = get_child_for_parent(db, child_id, parent.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Child not found")

    # Store old values for audit log
    old_value = {"name": child.name, "age": child.age}

    # Update only provided fields
    if data.name is not None:
        child.name = data.name
    if data.age is not None:
        child.age = data.age

    db.commit()
    db.refresh(child)

    # Audit log
    new_value = {"name": child.name, "age": child.age}
    create_audit_log(
        db, request, parent.id,
        action=AuditAction.CHILD_CREATED,  # Reuse action for update
        target_type="child",
        target_id=child.id,
        child_id=child.id,
        old_value=old_value,
        new_value=new_value,
    )

    return _child_to_response(child)


@router.delete(
    "/{child_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a child",
    dependencies=[Depends(require_csrf)],
)
def delete_child(
    request: Request,
    child_id: str,
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> None:
    """Delete a child and all related data (cascade). Parent must own the child."""
    auth_service, parent = auth

    try:
        child = get_child_for_parent(db, child_id, parent.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Child not found")

    # Store values for audit log before deletion
    old_value = {"id": child.id, "name": child.name, "age": child.age}

    db.delete(child)
    db.commit()

    # Audit log
    create_audit_log(
        db, request, parent.id,
        action=AuditAction.CHILD_DELETED,
        target_type="child",
        target_id=child_id,
        child_id=child_id,
        old_value=old_value,
    )

    return None
