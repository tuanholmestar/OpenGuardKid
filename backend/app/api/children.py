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
    ChildViewProvisionRequest,
    ChildViewProvisionResponse,
)
from backend.app.api.auth import get_current_parent, require_csrf
from backend.app.services.ownership import (
    get_child_for_actor,
    get_child_for_parent,
    get_children_for_actor,
    OwnershipError,
)
from backend.app.services.auth import hash_password
from backend.app.services.audit_log import create_audit_log
from backend.app.schemas.audit_log import AuditAction
from backend.app.core.crypto import encrypt_sensitive, decrypt_sensitive, EncryptionKeyError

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
    """Convert Child model to ChildResponse schema.

    Task A: name/age are AES-GCM encrypted at rest. We read from the encrypted
    columns when populated and fall back to plaintext for legacy un-backfilled rows.
    """
    def _decrypt(encrypted: str | None, plaintext: str | None) -> str | None:
        if encrypted is not None:
            return decrypt_sensitive(encrypted)
        return plaintext

    decrypted_name = _decrypt(child.name_encrypted, child.name)
    decrypted_age = (
        _decrypt(child.age_encrypted, str(child.age))
        if (child.age_encrypted is not None or child.age is not None)
        else None
    )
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
        name=decrypted_name,
        age=int(decrypted_age) if decrypted_age is not None else None,
        bonus_today_min=effective_bonus,
        bonus_date=effective_bonus_date,
        created_at=child.created_at.isoformat() if child.created_at else None,
        updated_at=child.updated_at.isoformat() if child.updated_at else None,
    )


def _encrypt_name_age(name: str, age: int | None) -> tuple[str | None, str | None]:
    """Encrypt child name and age for AES-GCM at-rest storage (Task A)."""
    name_ct = encrypt_sensitive(name)
    age_ct = encrypt_sensitive(str(age)) if age is not None else None
    return name_ct, age_ct


def _encrypt_name(name: str) -> str:
    """Encrypt a child name for AES-GCM at-rest storage (Task A)."""
    return encrypt_sensitive(name)


def _encrypt_age(age: int) -> str:
    """Encrypt a child age for AES-GCM at-rest storage (Task A)."""
    return encrypt_sensitive(str(age))


def _decrypt_name_age(child: Child) -> tuple[str | None, int | None]:
    """Decrypt a child's name/age from encrypted columns (Task A)."""
    def _decrypt(encrypted: str | None, plaintext: str | None) -> str | None:
        if encrypted is not None:
            return decrypt_sensitive(encrypted)
        return plaintext

    name = _decrypt(child.name_encrypted, child.name)
    age = _decrypt(child.age_encrypted, str(child.age)) if (child.age_encrypted is not None or child.age is not None) else None
    return name, (int(age) if age is not None else None)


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

    children = get_children_for_actor(db, parent)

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

    # Task A: Encrypt name/age at rest. Do not write plaintext for new rows.
    name_ct, age_ct = _encrypt_name_age(data.name, data.age)
    child = Child(
        id=child_id,
        parent_id=parent.id,
        name=None,
        age=None,
        name_encrypted=name_ct,
        age_encrypted=age_ct,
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
        new_value={"id": child.id, "name": data.name, "age": data.age},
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
    """Get child details. Parent must own the child; child-view its assigned child."""
    auth_service, parent = auth

    try:
        child = get_child_for_actor(db, child_id, parent)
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

    # Store old values for audit log (decrypt current values first)
    old_plain_name, old_plain_age = _decrypt_name_age(child)
    old_value = {"name": old_plain_name, "age": old_plain_age}

    # Update only provided fields (Task A: encrypt at rest, no plaintext for new writes)
    if data.name is not None:
        child.name = None
        child.name_encrypted = _encrypt_name(data.name)
    if data.age is not None:
        child.age = None
        child.age_encrypted = _encrypt_age(data.age)

    db.commit()
    db.refresh(child)

    # Audit log
    new_plain_name, new_plain_age = _decrypt_name_age(child)
    new_value = {"name": new_plain_name, "age": new_plain_age}
    create_audit_log(
        db, request, parent.id,
        action=AuditAction.CHILD_CREATED,  # Reuse action for update
        target_type="child",
        target_id=child.id,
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

    # Store values for audit log before deletion (decrypt current values)
    old_plain_name, old_plain_age = _decrypt_name_age(child)
    old_value = {"id": child.id, "name": old_plain_name, "age": old_plain_age}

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

@router.post(
    "/{child_id}/child-view",
    response_model=ChildViewProvisionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Provision a child-view identity for a child",
    dependencies=[Depends(require_csrf)],
)
def provision_child_view(
    request: Request,
    child_id: str,
    data: ChildViewProvisionRequest,
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> ChildViewProvisionResponse:
    """Provision a read-only child-view account for an owned child."""
    _, parent = auth

    # Verify ownership of the child
    try:
        child = get_child_for_parent(db, child_id, parent.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Child not found")

    # Prevent duplicate child-view identity for this child
    existing = db.execute(
        select(Parent).where(
            Parent.role == "child-view",
            Parent.child_view_child_id == child.id,
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=409, detail="Child view already provisioned")

    # Prevent email collision
    email = data.email.strip().lower()
    if db.execute(select(Parent).where(Parent.email == email)).scalar_one_or_none() is not None:
        raise HTTPException(status_code=409, detail="Email already registered")

    import secrets
    new_id = secrets.token_urlsafe(24)
    cv = Parent(
        id=new_id,
        email=email,
        password_hash=hash_password(data.password),
        full_name=data.full_name.strip(),
        role="child-view",
        is_active=True,
        child_view_child_id=child.id,
        consent_accepted_at=datetime.now(timezone.utc),
    )
    db.add(cv)
    db.commit()
    db.refresh(cv)

    return ChildViewProvisionResponse(
        id=cv.id,
        email=cv.email,
        role=cv.role,
        child_id=child.id,
        parent_id=parent.id,
    )
