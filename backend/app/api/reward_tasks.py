"""Reward Tasks API routes (F1)."""

from __future__ import annotations

from datetime import datetime, timezone
import secrets

from fastapi import APIRouter, Body, Depends, HTTPException, Request, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from backend.app.api.auth import (
    get_current_parent,
    require_csrf,
    require_csrf_allow_child_view,
)
from backend.app.api.children import get_effective_bonus_today_min
from backend.app.core.database import get_db
from backend.app.models import Device, Event, Parent, Policy, RewardTask
from backend.app.schemas.audit_log import AuditAction
from backend.app.schemas.reward_tasks import (
    RewardTaskCreateRequest,
    RewardTaskListResponse,
    RewardTaskResponse,
    RewardTaskReviewRequest,
    RewardTaskSubmitRequest,
)
from backend.app.services.audit_log import create_audit_log
from backend.app.services.ownership import OwnershipError, get_child_for_parent

router = APIRouter(prefix="/children/{child_id}/reward-tasks", tags=["Reward Tasks"])

AuthTuple = tuple["AuthService", Parent]

DAILY_REWARD_CAP_MIN = 180


def _task_to_response(task: RewardTask) -> RewardTaskResponse:
    return RewardTaskResponse(
        id=task.id,
        child_id=task.child_id,
        parent_id=task.parent_id,
        title=task.title,
        description=task.description,
        reward_minutes=task.reward_minutes,
        due_at=task.due_at.isoformat() if task.due_at else None,
        status=task.status,
        child_note=task.child_note,
        parent_note=task.parent_note,
        submitted_at=task.submitted_at.isoformat() if task.submitted_at else None,
        resolved_at=task.resolved_at.isoformat() if task.resolved_at else None,
        credited_at=task.credited_at.isoformat() if task.credited_at else None,
        created_at=task.created_at.isoformat() if task.created_at else "",
        updated_at=task.updated_at.isoformat() if task.updated_at else "",
    )


def _ensure_parent_only(parent: Parent) -> None:
    if getattr(parent, "role", "parent") == "child-view":
        raise HTTPException(status_code=403, detail="Child view cannot perform this action")


@router.post(
    "",
    response_model=RewardTaskResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a reward task for a child (Parent only)",
    dependencies=[Depends(require_csrf)],
)
def create_reward_task(
    request: Request,
    child_id: str,
    data: RewardTaskCreateRequest,
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> RewardTaskResponse:
    _, parent = auth
    _ensure_parent_only(parent)

    try:
        child = get_child_for_parent(db, child_id, parent.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Child not found")

    now = datetime.now(timezone.utc)
    due_at = data.due_at
    if due_at is not None and due_at.tzinfo is None:
        due_at = due_at.replace(tzinfo=timezone.utc)

    task = RewardTask(
        id=secrets.token_urlsafe(24),
        child_id=child.id,
        parent_id=parent.id,  # Server-derived from authenticated parent
        title=data.title,
        description=data.description,
        reward_minutes=data.reward_minutes,
        due_at=due_at,
        status="assigned",
        created_at=now,
        updated_at=now,
    )
    db.add(task)
    db.flush()

    create_audit_log(
        db,
        request,
        parent.id,
        action=AuditAction.REWARD_TASK_CREATED,
        target_type="reward_task",
        target_id=task.id,
        child_id=child.id,
        new_value={
            "id": task.id,
            "title": task.title,
            "reward_minutes": task.reward_minutes,
            "status": task.status,
        },
    )
    db.commit()
    db.refresh(task)
    return _task_to_response(task)


@router.get(
    "",
    response_model=RewardTaskListResponse,
    summary="List reward tasks for a child (Parent or scoped child-view)",
)
def list_reward_tasks(
    child_id: str,
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> RewardTaskListResponse:
    _, parent = auth

    try:
        child = get_child_for_parent(db, child_id, parent.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Child not found")

    tasks = db.execute(
        select(RewardTask)
        .where(RewardTask.child_id == child.id)
        .order_by(RewardTask.created_at.desc())
    ).scalars().all()

    return RewardTaskListResponse(tasks=[_task_to_response(t) for t in tasks])


@router.post(
    "/{task_id}/submit",
    response_model=RewardTaskResponse,
    summary="Mark an assigned reward task as submitted (scoped child-view or owning parent)",
    dependencies=[Depends(require_csrf_allow_child_view)],
)
def submit_reward_task(
    request: Request,
    child_id: str,
    task_id: str,
    data: RewardTaskSubmitRequest = Body(default_factory=RewardTaskSubmitRequest),
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> RewardTaskResponse:
    _, actor = auth

    try:
        child = get_child_for_parent(db, child_id, actor.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Child not found")

    task = db.execute(
        select(RewardTask).where(
            RewardTask.id == task_id,
            RewardTask.child_id == child.id,
        )
    ).scalar_one_or_none()
    if task is None:
        raise HTTPException(status_code=404, detail="Reward task not found")

    now = datetime.now(timezone.utc)
    result = db.execute(
        update(RewardTask)
        .where(
            RewardTask.id == task.id,
            RewardTask.child_id == child.id,
            RewardTask.status == "assigned",
        )
        .values(
            status="submitted",
            child_note=data.child_note,
            submitted_at=now,
            updated_at=now,
        )
        .execution_options(synchronize_session="fetch")
    )
    if (result.rowcount or 0) == 0:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only tasks in 'assigned' status can be submitted",
        )

    create_audit_log(
        db,
        request,
        child.parent_id,
        action=AuditAction.REWARD_TASK_SUBMITTED,
        target_type="reward_task",
        target_id=task.id,
        child_id=child.id,
        old_value={"status": "assigned"},
        new_value={
            "status": "submitted",
            "submitted_by_role": getattr(actor, "role", "parent"),
            "child_note": data.child_note,
        },
    )
    db.commit()
    db.refresh(task)
    return _task_to_response(task)


@router.post(
    "/{task_id}/review",
    response_model=RewardTaskResponse,
    summary="Approve or reject a submitted reward task (Parent only, idempotent)",
    dependencies=[Depends(require_csrf)],
)
def review_reward_task(
    request: Request,
    child_id: str,
    task_id: str,
    data: RewardTaskReviewRequest,
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> RewardTaskResponse:
    _, parent = auth
    _ensure_parent_only(parent)

    try:
        child = get_child_for_parent(db, child_id, parent.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Child not found")

    task = db.execute(
        select(RewardTask).where(
            RewardTask.id == task_id,
            RewardTask.child_id == child.id,
        )
    ).scalar_one_or_none()
    if task is None:
        raise HTTPException(status_code=404, detail="Reward task not found")

    now = datetime.now(timezone.utc)
    today = now.date()

    if data.decision == "reject":
        result = db.execute(
            update(RewardTask)
            .where(
                RewardTask.id == task.id,
                RewardTask.child_id == child.id,
                RewardTask.status == "submitted",
                RewardTask.credited_at.is_(None),
            )
            .values(
                status="rejected",
                parent_note=data.parent_note,
                resolved_at=now,
                updated_at=now,
            )
            .execution_options(synchronize_session="fetch")
        )
        if (result.rowcount or 0) == 0:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Task is not in 'submitted' status or has already been resolved",
            )

        create_audit_log(
            db,
            request,
            parent.id,
            action=AuditAction.REWARD_TASK_REJECTED,
            target_type="reward_task",
            target_id=task.id,
            child_id=child.id,
            old_value={"status": "submitted"},
            new_value={"status": "rejected", "parent_note": data.parent_note},
        )
        db.commit()
        db.refresh(task)
        return _task_to_response(task)

    # Approve path: fast-fail if already resolved/credited before checking daily cap
    if task.status != "submitted" or task.credited_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Task is not in 'submitted' status or has already been credited",
        )

    current_bonus = get_effective_bonus_today_min(child, today)
    if current_bonus + task.reward_minutes > DAILY_REWARD_CAP_MIN:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Approving this task ({task.reward_minutes}m) would exceed the "
                f"daily bonus cap of {DAILY_REWARD_CAP_MIN} minutes "
                f"(current today: {current_bonus}m)"
            ),
        )

    # Atomic conditional UPDATE prevents double-crediting under concurrent requests
    result = db.execute(
        update(RewardTask)
        .where(
            RewardTask.id == task.id,
            RewardTask.child_id == child.id,
            RewardTask.status == "submitted",
            RewardTask.credited_at.is_(None),
        )
        .values(
            status="approved",
            parent_note=data.parent_note,
            resolved_at=now,
            credited_at=now,
            updated_at=now,
        )
        .execution_options(synchronize_session="fetch")
    )
    if (result.rowcount or 0) == 0:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Task has already been resolved or credited",
        )

    old_bonus = current_bonus
    if child.bonus_date == today:
        child.bonus_today_min = int(child.bonus_today_min or 0) + task.reward_minutes
    else:
        child.bonus_today_min = task.reward_minutes
        child.bonus_date = today

    # Record override_granted telemetry event when active policy & child device exist
    active_policy = db.execute(
        select(Policy).where(Policy.child_id == child.id, Policy.is_active == True)  # noqa: E712
    ).scalar_one_or_none()
    if active_policy is not None:
        target_device = db.execute(
            select(Device)
            .where(Device.child_id == child.id)
            .order_by(Device.is_active.desc(), Device.created_at.desc())
            .limit(1)
        ).scalar_one_or_none()
        if target_device is not None:
            db.add(
                Event(
                    ts=now,
                    device_id=target_device.id,
                    child_id=child.id,
                    type="override_granted",
                    subject="reward_task_bonus",
                    duration_sec=task.reward_minutes * 60,
                    policy_id=active_policy.id,
                )
            )

    create_audit_log(
        db,
        request,
        parent.id,
        action=AuditAction.REWARD_TASK_APPROVED,
        target_type="reward_task",
        target_id=task.id,
        child_id=child.id,
        old_value={"status": "submitted", "bonus_today_min": old_bonus},
        new_value={
            "status": "approved",
            "reward_minutes": task.reward_minutes,
            "bonus_today_min": child.bonus_today_min,
            "parent_note": data.parent_note,
        },
    )
    db.commit()
    db.refresh(task)
    return _task_to_response(task)
