"""Policies API routes."""

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from typing import List, Optional
import hashlib
import json

from backend.app.core.database import get_db
from backend.app.models import Policy, Child
from backend.app.schemas.policies import (
    PolicyActivateRequest,
    PolicyActivateResponse,
    PolicyCreateRequest,
    PolicyListResponse,
    PolicyResponse,
    PolicyUpdateRequest,
    ActivePolicyResponse,
    PolicyIntegrityResponse,
)
from backend.app.api.auth import get_current_parent, require_csrf
from backend.app.services.ownership import get_child_for_parent, OwnershipError
import backend.app.services.policy_integrity as integrity
from backend.app.services.audit_log import create_audit_log
from backend.app.schemas.audit_log import AuditAction

router = APIRouter(prefix="/children/{child_id}/policies", tags=["Policies"])

# Type alias for the auth dependency return type
AuthTuple = tuple["AuthService", "Parent"]


def _policy_to_response(policy: Policy) -> PolicyResponse:
    """Convert Policy model to PolicyResponse schema."""
    return PolicyResponse(
        id=policy.id,
        child_id=policy.child_id,
        name=policy.name,
        version=policy.version,
        is_active=policy.is_active,
        weekday_limit_min=policy.weekday_limit_min,
        weekend_limit_min=policy.weekend_limit_min,
        group_limits=policy.group_limits_json,
        schedule_matrix=policy.schedule_matrix_json,
        app_rules=policy.app_rules_json,
        blocked_web_categories=policy.blocked_web_categories_json or [],
        blocked_domains=policy.blocked_domains_json or [],
        allowed_domains=policy.allowed_domains_json or [],
        safe_search_enabled=policy.safe_search_enabled,
        created_by_parent_id=policy.created_by_parent_id,
        created_at=policy.created_at.isoformat() if policy.created_at else None,
    )


def _compute_policy_checksum(policy: Policy) -> str:
    """Compute SHA-256 checksum of policy content for integrity verification."""
    # Create a deterministic representation of the policy
    content = {
        "id": policy.id,
        "child_id": policy.child_id,
        "name": policy.name,
        "version": policy.version,
        "weekday_limit_min": policy.weekday_limit_min,
        "weekend_limit_min": policy.weekend_limit_min,
        "group_limits": policy.group_limits_json,
        "schedule_matrix": policy.schedule_matrix_json,
        "app_rules": policy.app_rules_json,
        "blocked_web_categories": policy.blocked_web_categories_json or [],
        "blocked_domains": policy.blocked_domains_json or [],
        "allowed_domains": policy.allowed_domains_json or [],
        "safe_search_enabled": policy.safe_search_enabled,
    }
    # Sort keys for deterministic JSON
    content_str = json.dumps(content, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(content_str.encode()).hexdigest()


@router.get(
    "",
    response_model=PolicyListResponse,
    summary="List policies for a child",
)
def list_policies(
    child_id: str,
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> PolicyListResponse:
    """Get all policies for a child. Parent must own the child."""
    _, parent = auth

    try:
        child = get_child_for_parent(db, child_id, parent.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Child not found")

    policies = db.execute(
        select(Policy)
        .where(Policy.child_id == child_id)
        .order_by(Policy.version.desc())
    ).scalars().all()

    return PolicyListResponse(policies=[_policy_to_response(p) for p in policies])


@router.get(
    "/active",
    response_model=ActivePolicyResponse,
    summary="Get active policy for a child (for Agent)",
)
def get_active_policy(
    child_id: str,
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> ActivePolicyResponse:
    """Get the currently active policy for a child. Parent must own the child."""
    _, parent = auth

    try:
        child = get_child_for_parent(db, child_id, parent.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Child not found")

    policy = db.execute(
        select(Policy).where(
            Policy.child_id == child_id,
            Policy.is_active == True  # noqa: E712
        )
    ).scalar_one_or_none()

    if not policy:
        raise HTTPException(status_code=404, detail="No active policy found")

    # Production signs with Ed25519; development falls back to HMAC when keys
    # are absent. Never silently fall back to HMAC in production.
    use_ed25519 = bool(integrity.POLICY_ED25519_PRIVATE_KEY_B64 and integrity.POLICY_ED25519_PUBLIC_KEY_B64)
    algorithm = "ed25519" if use_ed25519 else "hmac"
    integrity_info = integrity.get_policy_integrity_info(policy, algorithm)

    return ActivePolicyResponse(
        policy=_policy_to_response(policy),
        policy_version=policy.version,
        signature=integrity_info["signature"],
        signature_algorithm=integrity_info["signature_algorithm"],
        key_id=integrity_info["key_id"],
        hmac_signature=None if use_ed25519 else integrity_info["signature"],
        hmac_algorithm=None if use_ed25519 else integrity_info["signature_algorithm"],
    )


@router.get(
    "/{policy_id}",
    response_model=PolicyResponse,
    summary="Get policy details by ID",
)
def get_policy(
    child_id: str,
    policy_id: str,
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> PolicyResponse:
    """Get policy details. Parent must own the child."""
    _, parent = auth

    try:
        child = get_child_for_parent(db, child_id, parent.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Child not found")

    policy = db.execute(
        select(Policy).where(
            Policy.id == policy_id,
            Policy.child_id == child_id,
        )
    ).scalar_one_or_none()

    if not policy:
        raise HTTPException(status_code=404, detail="Policy not found")

    return _policy_to_response(policy)


@router.post(
    "",
    response_model=PolicyResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new policy version",
    dependencies=[Depends(require_csrf)],
)
def create_policy(
    request: Request,
    child_id: str,
    data: PolicyCreateRequest,
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> PolicyResponse:
    """Create a new policy for a child. Parent must own the child."""
    auth_service, parent = auth

    try:
        child = get_child_for_parent(db, child_id, parent.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Child not found")

    # Determine next version number - use max existing version + 1
    # This prevents version reuse after deletion
    max_version = db.execute(
        select(func.max(Policy.version)).where(Policy.child_id == child_id)
    ).scalar() or 0
    next_version = max_version + 1

    import secrets
    policy_id = secrets.token_urlsafe(24)

    try:
        policy = Policy(
            id=policy_id,
            child_id=child_id,
            name=data.name,
            version=next_version,
            is_active=False,  # New policies are inactive by default
            weekday_limit_min=data.weekday_limit_min,
            weekend_limit_min=data.weekend_limit_min,
            group_limits_json=data.group_limits.model_dump(),
            schedule_matrix_json=data.schedule_matrix,
            app_rules_json=[rule.model_dump() for rule in data.app_rules],
            blocked_web_categories_json=data.blocked_web_categories,
            blocked_domains_json=data.blocked_domains,
            allowed_domains_json=data.allowed_domains,
            safe_search_enabled=data.safe_search_enabled,
            created_by_parent_id=parent.id,
        )
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))

    db.add(policy)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        err = str(exc).lower()
        if "uq_policies_child_version" in err or "policies.child_id" in err or "unique" in err:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Policy version conflict; please retry",
            )
        raise
    db.refresh(policy)

    # Audit log
    create_audit_log(
        db, request, parent.id,
        action=AuditAction.POLICY_CREATED,
        target_type="policy",
        target_id=policy.id,
        child_id=child_id,
        new_value={"policy_id": policy.id, "version": policy.version, "name": policy.name},
    )

    return _policy_to_response(policy)


@router.patch(
    "/{policy_id}",
    response_model=PolicyResponse,
    summary="Update a policy (creates new version)",
    dependencies=[Depends(require_csrf)],
)
def update_policy(
    request: Request,
    child_id: str,
    policy_id: str,
    data: PolicyUpdateRequest,
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> PolicyResponse:
    """
    Update a policy by creating a new version.
    Parent must own the child.
    """
    auth_service, parent = auth

    try:
        child = get_child_for_parent(db, child_id, parent.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Child not found")

    # Get existing policy
    existing_policy = db.execute(
        select(Policy).where(
            Policy.id == policy_id,
            Policy.child_id == child_id,
        )
    ).scalar_one_or_none()

    if not existing_policy:
        raise HTTPException(status_code=404, detail="Policy not found")

    # Store old values for audit log
    old_value = {
        "policy_id": existing_policy.id,
        "version": existing_policy.version,
        "name": existing_policy.name,
        "weekday_limit_min": existing_policy.weekday_limit_min,
        "weekend_limit_min": existing_policy.weekend_limit_min,
    }

    # Create new version with updated fields - use max existing version + 1
    max_version = db.execute(
        select(func.max(Policy.version)).where(Policy.child_id == child_id)
    ).scalar() or 0
    next_version = max_version + 1

    import secrets
    new_policy_id = secrets.token_urlsafe(24)

    # Start with existing values, override with provided ones
    try:
        new_policy = Policy(
            id=new_policy_id,
            child_id=child_id,
            name=data.name if data.name is not None else existing_policy.name,
            version=next_version,
            is_active=False,  # New versions are inactive by default
            weekday_limit_min=data.weekday_limit_min if data.weekday_limit_min is not None else existing_policy.weekday_limit_min,
            weekend_limit_min=data.weekend_limit_min if data.weekend_limit_min is not None else existing_policy.weekend_limit_min,
            group_limits_json=data.group_limits.model_dump() if data.group_limits is not None else existing_policy.group_limits_json,
            schedule_matrix_json=data.schedule_matrix if data.schedule_matrix is not None else existing_policy.schedule_matrix_json,
            app_rules_json=[rule.model_dump() for rule in data.app_rules] if data.app_rules is not None else existing_policy.app_rules_json,
            blocked_web_categories_json=data.blocked_web_categories if data.blocked_web_categories is not None else (existing_policy.blocked_web_categories_json or []),
            blocked_domains_json=data.blocked_domains if data.blocked_domains is not None else (existing_policy.blocked_domains_json or []),
            allowed_domains_json=data.allowed_domains if data.allowed_domains is not None else (existing_policy.allowed_domains_json or []),
            safe_search_enabled=data.safe_search_enabled if data.safe_search_enabled is not None else existing_policy.safe_search_enabled,
            created_by_parent_id=parent.id,
        )
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))

    db.add(new_policy)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        err = str(exc).lower()
        if "uq_policies_child_version" in err or "policies.child_id" in err or "unique" in err:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Policy version conflict; please retry",
            )
        raise
    db.refresh(new_policy)

    # Audit log
    new_value = {
        "policy_id": new_policy.id,
        "version": new_policy.version,
        "name": new_policy.name,
        "weekday_limit_min": new_policy.weekday_limit_min,
        "weekend_limit_min": new_policy.weekend_limit_min,
    }
    create_audit_log(
        db, request, parent.id,
        action=AuditAction.POLICY_UPDATED,
        target_type="policy",
        target_id=new_policy.id,
        child_id=child_id,
        old_value=old_value,
        new_value=new_value,
    )

    return _policy_to_response(new_policy)


@router.post(
    "/{policy_id}/activate",
    response_model=PolicyActivateResponse,
    summary="Activate a policy (deactivates others)",
    dependencies=[Depends(require_csrf)],
)
def activate_policy(
    request: Request,
    child_id: str,
    policy_id: str,
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> PolicyActivateResponse:
    """Activate a policy. Parent must own the child. Only one policy can be active per child."""
    auth_service, parent = auth

    try:
        child = get_child_for_parent(db, child_id, parent.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Child not found")

    policy = db.execute(
        select(Policy).where(
            Policy.id == policy_id,
            Policy.child_id == child_id,
        )
    ).scalar_one_or_none()

    if not policy:
        raise HTTPException(status_code=404, detail="Policy not found")

    # Store old value for audit log
    old_value = {"policy_id": policy.id, "version": policy.version, "is_active": policy.is_active}

    # Deactivate all other policies for this child before activating the new one.
    # The partial unique index (one active policy per child) must not see the target
    # active while the previous active policy is still active, so the deactivation
    # is flushed before the target is activated.
    for p in db.execute(
        select(Policy).where(
            Policy.child_id == child_id,
            Policy.is_active == True  # noqa: E712
        )
    ).scalars().all():
        p.is_active = False
    db.flush()

    # Activate this policy
    policy.is_active = True
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        err = str(exc).lower()
        if "uq_policies_active_per_child" in err or "unique" in err:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Policy version conflict; please retry",
            )
        raise
    db.refresh(policy)

    # Audit log
    new_value = {"policy_id": policy.id, "version": policy.version, "is_active": policy.is_active}
    create_audit_log(
        db, request, parent.id,
        action=AuditAction.POLICY_ACTIVATED,
        target_type="policy",
        target_id=policy.id,
        child_id=child_id,
        old_value=old_value,
        new_value=new_value,
    )

    return PolicyActivateResponse(
        policy_version=policy.version,
        state={},  # Dashboard state - populated by frontend
    )


@router.get(
    "/{policy_id}/integrity",
    response_model=PolicyIntegrityResponse,
    summary="Get policy integrity checksum",
)
def get_policy_integrity(
    child_id: str,
    policy_id: str,
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> PolicyIntegrityResponse:
    """Get policy integrity checksum for verification. Parent must own the child."""
    _, parent = auth

    try:
        child = get_child_for_parent(db, child_id, parent.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Child not found")

    policy = db.execute(
        select(Policy).where(
            Policy.id == policy_id,
            Policy.child_id == child_id,
        )
    ).scalar_one_or_none()

    if not policy:
        raise HTTPException(status_code=404, detail="Policy not found")

    # Production uses Ed25519; development falls back to HMAC when keys absent.
    use_ed25519 = bool(integrity.POLICY_ED25519_PRIVATE_KEY_B64 and integrity.POLICY_ED25519_PUBLIC_KEY_B64)
    algorithm = "ed25519" if use_ed25519 else "hmac"
    integrity_info = integrity.get_policy_integrity_info(policy, algorithm)

    return PolicyIntegrityResponse(
        policy_id=integrity_info["policy_id"],
        version=integrity_info["version"],
        checksum=integrity_info["checksum"],
        algorithm=integrity_info["algorithm"],
        signature=integrity_info["signature"],
        signature_algorithm=integrity_info["signature_algorithm"],
        key_id=integrity_info["key_id"],
        hmac_signature=None if use_ed25519 else integrity_info["signature"],
        hmac_algorithm=None if use_ed25519 else integrity_info["signature_algorithm"],
    )
