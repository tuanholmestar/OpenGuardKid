"""App Group Budgets API routes (F1)."""

from __future__ import annotations

from datetime import datetime, timezone
import secrets

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from backend.app.api.auth import get_current_parent, require_csrf
from backend.app.core.database import get_db
from backend.app.models import AppGroup, AppGroupItem, Event, Parent
from backend.app.models.event import decrypted_subject
from backend.app.schemas.app_groups import (
    AppGroupCreateRequest,
    AppGroupDeleteResponse,
    AppGroupItemInput,
    AppGroupItemResponse,
    AppGroupListResponse,
    AppGroupResponse,
    AppGroupUpdateRequest,
    AppGroupUsageEntry,
    AppGroupUsageResponse,
)
from backend.app.schemas.audit_log import AuditAction
from backend.app.services.audit_log import create_audit_log
from backend.app.services.ownership import OwnershipError, get_child_for_parent

router = APIRouter(prefix="/children/{child_id}/app-groups", tags=["App Groups"])

AuthTuple = tuple["AuthService", Parent]


def _group_to_response(group: AppGroup) -> AppGroupResponse:
    items_sorted = sorted(group.items, key=lambda item: item.app_identifier)
    return AppGroupResponse(
        id=group.id,
        child_id=group.child_id,
        name=group.name,
        description=group.description,
        daily_limit_min=group.daily_limit_min,
        is_archived=bool(group.is_archived),
        items=[
            AppGroupItemResponse(
                id=item.id,
                app_identifier=item.app_identifier,
                display_name=item.display_name,
            )
            for item in items_sorted
        ],
        created_at=group.created_at.isoformat() if group.created_at else "",
        updated_at=group.updated_at.isoformat() if group.updated_at else "",
    )


def _validate_items_no_conflicts(
    db: Session,
    child_id: str,
    items: list[AppGroupItemInput],
    *,
    exclude_group_id: str | None = None,
) -> list[AppGroupItemInput]:
    """Ensure items contain no duplicates within payload or across other groups of this child."""
    seen: set[str] = set()
    for item in items:
        if item.app_identifier in seen:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Duplicate app_identifier '{item.app_identifier}' in request",
            )
        seen.add(item.app_identifier)

    if not seen:
        return items

    conflict_query = select(AppGroupItem).where(
        AppGroupItem.child_id == child_id,
        AppGroupItem.app_identifier.in_(seen),
    )
    if exclude_group_id is not None:
        conflict_query = conflict_query.where(AppGroupItem.group_id != exclude_group_id)

    conflict = db.execute(conflict_query).scalars().first()
    if conflict is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"App '{conflict.app_identifier}' already belongs to another group for this child",
        )
    return items


def _ensure_parent_only(parent: Parent) -> None:
    if getattr(parent, "role", "parent") == "child-view":
        raise HTTPException(status_code=403, detail="Child view cannot modify app groups")


@router.post(
    "",
    response_model=AppGroupResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an app group with independent daily budget for a child",
    dependencies=[Depends(require_csrf)],
)
def create_app_group(
    request: Request,
    child_id: str,
    data: AppGroupCreateRequest,
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> AppGroupResponse:
    _, parent = auth
    _ensure_parent_only(parent)

    try:
        child = get_child_for_parent(db, child_id, parent.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Child not found")

    existing_name = db.execute(
        select(AppGroup).where(AppGroup.child_id == child.id, AppGroup.name == data.name)
    ).scalar_one_or_none()
    if existing_name is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"App group named '{data.name}' already exists for this child",
        )

    _validate_items_no_conflicts(db, child.id, data.items)

    now = datetime.now(timezone.utc)
    group = AppGroup(
        id=secrets.token_urlsafe(24),
        child_id=child.id,
        name=data.name,
        description=data.description,
        daily_limit_min=data.daily_limit_min,
        is_archived=False,
        created_at=now,
        updated_at=now,
    )
    db.add(group)

    try:
        db.flush()
        for item in data.items:
            db.add(
                AppGroupItem(
                    id=secrets.token_urlsafe(24),
                    group_id=group.id,
                    child_id=child.id,
                    app_identifier=item.app_identifier,
                    display_name=item.display_name,
                )
            )
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Duplicate app group name or app_identifier conflict",
        )

    create_audit_log(
        db,
        request,
        parent.id,
        action=AuditAction.APP_GROUP_CREATED,
        target_type="app_group",
        target_id=group.id,
        child_id=child.id,
        new_value={
            "id": group.id,
            "name": group.name,
            "daily_limit_min": group.daily_limit_min,
            "items": [i.app_identifier for i in data.items],
        },
    )
    db.commit()

    refreshed = db.execute(
        select(AppGroup)
        .options(selectinload(AppGroup.items))
        .where(AppGroup.id == group.id)
    ).scalar_one()
    return _group_to_response(refreshed)


@router.get(
    "",
    response_model=AppGroupListResponse,
    summary="List app groups for a child (Parent or scoped child-view)",
)
def list_app_groups(
    child_id: str,
    include_archived: bool = Query(default=False),
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> AppGroupListResponse:
    _, parent = auth

    try:
        child = get_child_for_parent(db, child_id, parent.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Child not found")

    query = (
        select(AppGroup)
        .options(selectinload(AppGroup.items))
        .where(AppGroup.child_id == child.id)
    )
    if not include_archived:
        query = query.where(AppGroup.is_archived == False)  # noqa: E712
    query = query.order_by(AppGroup.created_at.desc())

    groups = db.execute(query).scalars().all()
    return AppGroupListResponse(groups=[_group_to_response(g) for g in groups])


@router.get(
    "/usage",
    response_model=AppGroupUsageResponse,
    summary="Get today's independent daily usage per active app group",
)
def get_app_group_usage(
    child_id: str,
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> AppGroupUsageResponse:
    _, parent = auth

    try:
        child = get_child_for_parent(db, child_id, parent.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Child not found")

    now = datetime.now(timezone.utc)
    today_start = datetime(now.year, now.month, now.day, tzinfo=timezone.utc)

    active_groups = db.execute(
        select(AppGroup)
        .options(selectinload(AppGroup.items))
        .where(AppGroup.child_id == child.id, AppGroup.is_archived == False)  # noqa: E712
        .order_by(AppGroup.created_at.asc())
    ).scalars().all()

    app_to_group: dict[str, str] = {}
    used_sec_by_group: dict[str, int] = {}
    for group in active_groups:
        used_sec_by_group[group.id] = 0
        for item in group.items:
            app_to_group[item.app_identifier.strip().lower()] = group.id

    if app_to_group:
        events = db.execute(
            select(Event).where(
                Event.child_id == child.id,
                Event.type.in_(["app_start", "app_stop"]),
                Event.ts >= today_start,
            )
        ).scalars().all()

        for ev in events:
            try:
                subj = decrypted_subject(ev).strip().lower()
            except Exception:
                continue
            matched_group_id = app_to_group.get(subj)
            if matched_group_id is not None:
                used_sec_by_group[matched_group_id] += int(ev.duration_sec or 0)

    usage_entries: list[AppGroupUsageEntry] = []
    for group in active_groups:
        used_sec = used_sec_by_group.get(group.id, 0)
        used_min = round(used_sec / 60, 2)
        if group.daily_limit_min is None:
            remaining_min = None
            exceeded = False
        else:
            limit_sec = group.daily_limit_min * 60
            remaining_min = round(max(limit_sec - used_sec, 0) / 60, 2)
            exceeded = used_sec >= limit_sec

        usage_entries.append(
            AppGroupUsageEntry(
                group_id=group.id,
                name=group.name,
                daily_limit_min=group.daily_limit_min,
                used_min=used_min,
                remaining_min=remaining_min,
                exceeded=exceeded,
            )
        )

    return AppGroupUsageResponse(
        child_id=child.id,
        date=now.date().isoformat(),
        groups=usage_entries,
    )


@router.patch(
    "/{group_id}",
    response_model=AppGroupResponse,
    summary="Update an app group (budget, metadata, archive state, or items)",
    dependencies=[Depends(require_csrf)],
)
def update_app_group(
    request: Request,
    child_id: str,
    group_id: str,
    data: AppGroupUpdateRequest,
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> AppGroupResponse:
    _, parent = auth
    _ensure_parent_only(parent)

    try:
        child = get_child_for_parent(db, child_id, parent.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Child not found")

    group = db.execute(
        select(AppGroup)
        .options(selectinload(AppGroup.items))
        .where(AppGroup.id == group_id, AppGroup.child_id == child.id)
    ).scalar_one_or_none()
    if group is None:
        raise HTTPException(status_code=404, detail="App group not found")

    old_value = {
        "name": group.name,
        "description": group.description,
        "daily_limit_min": group.daily_limit_min,
        "is_archived": bool(group.is_archived),
        "items": sorted(item.app_identifier for item in group.items),
    }

    fields_set = data.model_fields_set

    if "name" in fields_set and data.name is not None and data.name != group.name:
        dup_name = db.execute(
            select(AppGroup).where(
                AppGroup.child_id == child.id,
                AppGroup.name == data.name,
                AppGroup.id != group.id,
            )
        ).scalar_one_or_none()
        if dup_name is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"App group named '{data.name}' already exists for this child",
            )
        group.name = data.name

    if "description" in fields_set:
        group.description = data.description

    if "daily_limit_min" in fields_set:
        group.daily_limit_min = data.daily_limit_min

    archiving_now = False
    if "is_archived" in fields_set and data.is_archived is not None:
        archiving_now = bool(data.is_archived) and not bool(group.is_archived)
        group.is_archived = bool(data.is_archived)

    try:
        if archiving_now:
            # Release items so archived group does not block active assignments
            db.execute(delete(AppGroupItem).where(AppGroupItem.group_id == group.id))
            db.flush()
        elif "items" in fields_set and data.items is not None:
            if group.is_archived and len(data.items) > 0:
                raise HTTPException(
                    status_code=422,
                    detail="Cannot assign items to an archived app group",
                )
            _validate_items_no_conflicts(
                db, child.id, data.items, exclude_group_id=group.id
            )
            db.execute(delete(AppGroupItem).where(AppGroupItem.group_id == group.id))
            db.flush()
            for item in data.items:
                db.add(
                    AppGroupItem(
                        id=secrets.token_urlsafe(24),
                        group_id=group.id,
                        child_id=child.id,
                        app_identifier=item.app_identifier,
                        display_name=item.display_name,
                    )
                )
            db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Duplicate app group name or app_identifier conflict",
        )

    group.updated_at = datetime.now(timezone.utc)
    db.flush()

    updated_items = db.execute(
        select(AppGroupItem.app_identifier).where(AppGroupItem.group_id == group.id)
    ).scalars().all()

    create_audit_log(
        db,
        request,
        parent.id,
        action=AuditAction.APP_GROUP_UPDATED,
        target_type="app_group",
        target_id=group.id,
        child_id=child.id,
        old_value=old_value,
        new_value={
            "name": group.name,
            "description": group.description,
            "daily_limit_min": group.daily_limit_min,
            "is_archived": bool(group.is_archived),
            "items": sorted(updated_items),
        },
    )
    db.commit()

    db.expire_all()
    refreshed = db.execute(
        select(AppGroup)
        .options(selectinload(AppGroup.items))
        .where(AppGroup.id == group.id)
    ).scalar_one()
    return _group_to_response(refreshed)


@router.delete(
    "/{group_id}",
    response_model=AppGroupDeleteResponse,
    summary="Archive (?archive=true, releasing items) or hard-delete an app group",
    dependencies=[Depends(require_csrf)],
)
def delete_app_group(
    request: Request,
    child_id: str,
    group_id: str,
    archive: bool = Query(default=False),
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> AppGroupDeleteResponse:
    _, parent = auth
    _ensure_parent_only(parent)

    try:
        child = get_child_for_parent(db, child_id, parent.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Child not found")

    group = db.execute(
        select(AppGroup)
        .options(selectinload(AppGroup.items))
        .where(AppGroup.id == group_id, AppGroup.child_id == child.id)
    ).scalar_one_or_none()
    if group is None:
        raise HTTPException(status_code=404, detail="App group not found")

    old_value = {
        "id": group.id,
        "name": group.name,
        "daily_limit_min": group.daily_limit_min,
        "items": sorted(item.app_identifier for item in group.items),
    }

    if archive:
        group.is_archived = True
        group.updated_at = datetime.now(timezone.utc)
        db.execute(delete(AppGroupItem).where(AppGroupItem.group_id == group.id))
        db.flush()
        create_audit_log(
            db,
            request,
            parent.id,
            action=AuditAction.APP_GROUP_ARCHIVED,
            target_type="app_group",
            target_id=group.id,
            child_id=child.id,
            old_value=old_value,
            new_value={"id": group.id, "is_archived": True, "items": []},
        )
        db.commit()
        return AppGroupDeleteResponse(id=group_id, archived=True, deleted=False)

    db.delete(group)
    db.flush()
    create_audit_log(
        db,
        request,
        parent.id,
        action=AuditAction.APP_GROUP_DELETED,
        target_type="app_group",
        target_id=group_id,
        child_id=child.id,
        old_value=old_value,
    )
    db.commit()
    return AppGroupDeleteResponse(id=group_id, archived=False, deleted=True)
