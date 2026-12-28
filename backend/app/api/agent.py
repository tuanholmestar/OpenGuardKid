"""Agent API routes for Windows Agent integration."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from backend.app.core.database import get_db
from backend.app.models import AppGroup, Device
from backend.app.schemas.app_groups import (
    AgentAppGroup,
    AgentAppGroupItem,
    AgentAppGroupsResponse,
)
from backend.app.schemas.policies import AgentPolicyResponse
from backend.app.api.deps import get_current_device
from backend.app.services.policy_integrity import get_agent_policy_response

router = APIRouter(prefix="/api/agent", tags=["Agent"])


@router.get(
    "/policy",
    response_model=AgentPolicyResponse,
    summary="Get active policy for the authenticated device's child",
)
def get_agent_policy(
    device: Device = Depends(get_current_device),
    db: Session = Depends(get_db),
) -> AgentPolicyResponse:
    """
    Get the active policy for the child associated with the authenticated device.
    
    Authentication: Bearer token (Device Token)
    Authorization: Device must be valid and not revoked.
    Returns only the active policy for the device's child.
    """
    from backend.app.models import Policy
    
    # Find active policy for this device's child
    active_policy = db.execute(
        select(Policy).where(
            Policy.child_id == device.child_id,
            Policy.is_active == True  # noqa: E712
        )
    ).scalar_one_or_none()
    
    if not active_policy:
        raise HTTPException(
            status_code=404, 
            detail="No active policy found for this child"
        )
    
    # Get policy response with integrity info
    response_data = get_agent_policy_response(active_policy)
    
    return AgentPolicyResponse(**response_data)


@router.get(
    "/app-groups",
    response_model=AgentAppGroupsResponse,
    summary="Get active app groups and daily budgets for the authenticated device's child",
)
def get_agent_app_groups(
    device: Device = Depends(get_current_device),
    db: Session = Depends(get_db),
) -> AgentAppGroupsResponse:
    """Return all non-archived AppGroups and their items for ``device.child_id``."""
    groups = db.execute(
        select(AppGroup)
        .options(selectinload(AppGroup.items))
        .where(
            AppGroup.child_id == device.child_id,
            AppGroup.is_archived == False,  # noqa: E712
        )
        .order_by(AppGroup.created_at.asc())
    ).scalars().all()

    return AgentAppGroupsResponse(
        child_id=device.child_id,
        groups=[
            AgentAppGroup(
                id=g.id,
                name=g.name,
                daily_limit_min=g.daily_limit_min,
                items=[
                    AgentAppGroupItem(
                        app_identifier=item.app_identifier,
                        display_name=item.display_name,
                    )
                    for item in sorted(g.items, key=lambda i: i.app_identifier)
                ],
            )
            for g in groups
        ],
    )
