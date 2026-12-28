"""Children API routes."""

from datetime import date, datetime, timezone
import secrets
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.models import (
    AccessRequest,
    Child,
    Command,
    Device,
    Event,
    PairingCode,
    Parent,
    Policy,
    Session as SessionModel,
)
from backend.app.schemas.children import (
    ChildCreateRequest,
    ChildListResponse,
    ChildResponse,
    ChildUpdateRequest,
    ChildViewAccountResponse,
    ChildViewCreateRequest,
    ChildViewListResponse,
    ChildViewRevokeResponse,
)
from backend.app.api.auth import get_current_parent, require_csrf
from backend.app.services.auth import hash_password
from backend.app.services.ownership import get_child_for_parent, OwnershipError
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
    """Delete a child and all related data in a single consistent transaction.

    Revokes all linked child-view accounts and sessions, deletes all devices
    (invalidating device access/refresh tokens immediately), cascades events,
    commands, access requests, pairing codes, and policies, and writes an
    immutable audit log before committing once.
    """
    _, parent = auth

    if getattr(parent, "role", "parent") != "parent":
        raise HTTPException(status_code=403, detail="Only parent accounts can delete children")

    try:
        child = get_child_for_parent(db, child_id, parent.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Child not found")

    # Store values for audit log before deletion (decrypt current values)
    old_plain_name, old_plain_age = _decrypt_name_age(child)
    old_value = {"id": child.id, "name": old_plain_name, "age": old_plain_age}

    # 1. Invalidate all child-view accounts and delete their sessions
    child_view_accounts = db.execute(
        select(Parent).where(
            Parent.role == "child-view",
            Parent.child_view_child_id == child.id,
        )
    ).scalars().all()
    if child_view_accounts:
        cv_ids = [acc.id for acc in child_view_accounts]
        db.execute(delete(SessionModel).where(SessionModel.user_id.in_(cv_ids)))
        for acc in child_view_accounts:
            acc.is_active = False

    # 2. Deactivate devices (clearing token hashes) before ORM cascade deletion
    devices = db.execute(
        select(Device).where(Device.child_id == child.id)
    ).scalars().all()
    for device in devices:
        device.is_active = False
        device.refresh_token_hash = None
        device.refresh_token_previous_hash = None
        device.refresh_token_expires_at = None

    # 3. Delete child via ORM cascade (SQLAlchemy unit-of-work orders Event/Command/
    #    AccessRequest/PairingCode/Device/Policy deletions safely and detaches
    #    in-session instances cleanly without expiring PK attributes).
    db.delete(child)
    db.flush()

    # 4. Write immutable audit log in the same transaction
    create_audit_log(
        db,
        request,
        parent.id,
        action=AuditAction.CHILD_DELETED,
        target_type="child",
        target_id=child_id,
        child_id=child_id,
        old_value=old_value,
    )

    # 5. Single atomic commit
    db.commit()
    return None


@router.post(
    "/{child_id}/child-view",
    response_model=ChildViewAccountResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Provision a delegated read-only child-view account for a child",
    dependencies=[Depends(require_csrf)],
)
def provision_child_view(
    request: Request,
    child_id: str,
    data: ChildViewCreateRequest,
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> ChildViewAccountResponse:
    """Create a read-only child-view account scoped strictly to an owned child."""
    _, parent = auth

    if getattr(parent, "role", "parent") != "parent":
        raise HTTPException(
            status_code=403,
            detail="Only parent accounts can provision child-view accounts",
        )

    try:
        child = get_child_for_parent(db, child_id, parent.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Child not found")

    email = data.email.strip().lower()
    existing = db.execute(
        select(Parent).where(Parent.email == email)
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=409, detail="Email already registered")

    now = datetime.now(timezone.utc)
    decrypted_child_name, _ = _decrypt_name_age(child)
    resolved_full_name = (
        data.full_name.strip()
        if data.full_name and data.full_name.strip()
        else f"Child View ({decrypted_child_name or email.split('@')[0]})"[:120]
    )

    account = Parent(
        id=secrets.token_urlsafe(24),
        email=email,
        password_hash=hash_password(data.password),
        full_name=resolved_full_name,
        role="child-view",
        child_view_child_id=child.id,
        is_active=True,
        consent_accepted_at=now,
    )
    db.add(account)
    db.flush()

    create_audit_log(
        db,
        request,
        parent.id,
        action=AuditAction.PROVISION_CHILD_VIEW,
        target_type="parent",
        target_id=account.id,
        child_id=child.id,
        new_value={
            "id": account.id,
            "email": account.email,
            "full_name": account.full_name,
            "role": "child-view",
            "child_id": child.id,
        },
    )
    db.commit()
    db.refresh(account)

    return ChildViewAccountResponse(
        id=account.id,
        email=account.email,
        full_name=account.full_name,
        role="child-view",
        child_id=child.id,
        is_active=account.is_active,
        created_at=account.created_at.isoformat(),
    )


@router.get(
    "/{child_id}/child-view",
    response_model=ChildViewListResponse,
    summary="List child-view accounts bound to a child",
)
def list_child_view_accounts(
    child_id: str,
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> ChildViewListResponse:
    """List delegated child-view accounts bound to an owned child (no password hashes)."""
    _, parent = auth

    if getattr(parent, "role", "parent") != "parent":
        raise HTTPException(
            status_code=403,
            detail="Only parent accounts can view child-view accounts",
        )

    try:
        child = get_child_for_parent(db, child_id, parent.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Child not found")

    accounts = db.execute(
        select(Parent)
        .where(
            Parent.role == "child-view",
            Parent.child_view_child_id == child.id,
        )
        .order_by(Parent.created_at.desc())
    ).scalars().all()

    return ChildViewListResponse(
        accounts=[
            ChildViewAccountResponse(
                id=acc.id,
                email=acc.email,
                full_name=acc.full_name,
                role=acc.role,
                child_id=child.id,
                is_active=acc.is_active,
                created_at=acc.created_at.isoformat(),
            )
            for acc in accounts
        ]
    )


@router.delete(
    "/{child_id}/child-view/{account_id}",
    response_model=ChildViewRevokeResponse,
    summary="Revoke a child-view account and terminate all its sessions immediately",
    dependencies=[Depends(require_csrf)],
)
def revoke_child_view(
    request: Request,
    child_id: str,
    account_id: str,
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> ChildViewRevokeResponse:
    """Deactivate a child-view account and delete all of its active sessions."""
    _, parent = auth

    if getattr(parent, "role", "parent") != "parent":
        raise HTTPException(
            status_code=403,
            detail="Only parent accounts can revoke child-view accounts",
        )

    try:
        child = get_child_for_parent(db, child_id, parent.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Child not found")

    account = db.execute(
        select(Parent).where(
            Parent.id == account_id,
            Parent.role == "child-view",
            Parent.child_view_child_id == child.id,
        )
    ).scalar_one_or_none()
    if account is None:
        raise HTTPException(status_code=404, detail="Child-view account not found")

    was_active = account.is_active
    account.is_active = False
    db.execute(delete(SessionModel).where(SessionModel.user_id == account.id))

    create_audit_log(
        db,
        request,
        parent.id,
        action=AuditAction.REVOKE_CHILD_VIEW,
        target_type="parent",
        target_id=account.id,
        child_id=child.id,
        old_value={"id": account.id, "email": account.email, "is_active": was_active},
        new_value={"id": account.id, "is_active": False},
    )
    db.commit()

    return ChildViewRevokeResponse(revoked=True, account_id=account_id)
