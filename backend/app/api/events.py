"""Event ingestion and management API routes for Windows Agent and Dashboard."""

from fastapi import APIRouter, Depends, HTTPException, Header, Request, status, Query
from fastapi.responses import JSONResponse
from sqlalchemy import select, func, and_, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from datetime import datetime, timezone, timedelta
from typing import Optional, List
import hashlib

from backend.app.core.database import get_db
from backend.app.models import Device, Event, Child, Policy
from backend.app.models.event import decrypted_subject
from backend.app.services.event_subject_crypto import subject_blind_index
from backend.app.schemas.events import (
    EventCreateRequest,
    EventBatchRequest,
    EventResponse,
    EventListResponse,
    EventType,
)
from backend.app.api.deps import get_current_device
from backend.app.api.auth import get_current_parent, require_csrf
from backend.app.services.ownership import get_child_for_parent, OwnershipError
from backend.app.services.audit_log import create_audit_log
from backend.app.schemas.audit_log import AuditAction

router = APIRouter(prefix="/events", tags=["Events"])

AuthTuple = tuple["AuthService", "Parent"]

# Tolerance for client clock skew when validating event timestamps.
MAX_FUTURE_SKEW_SECONDS = 300


def _event_to_response(event: Event) -> EventResponse:
    return EventResponse(
        id=event.id,
        ts=event.ts.isoformat() if event.ts else None,
        device_id=event.device_id,
        child_id=event.child_id,
        type=event.type,
        subject=decrypted_subject(event),
        duration_sec=event.duration_sec,
        policy_id=event.policy_id,
    )


def _subjects_match(existing: Event, subject: str) -> bool:
    """Compare a stored event's subject to an incoming plaintext subject.

    Uses the blind index when present; falls back to the plaintext column for
    legacy rows that have not been backfilled (NULL blind index).
    """
    cleaned = subject.strip()
    if existing.subject_blind_index:
        return existing.subject_blind_index == subject_blind_index(cleaned)
    return existing.subject == cleaned


def _content_hash(
    device_id: str,
    child_id: str,
    event_type: str,
    subject: str,
    ts: datetime,
    duration_sec: int,
    policy_id: str,
) -> str:
    """Deterministic content hash used for duplicate detection without an idempotency key."""
    payload = "|".join(
        [
            device_id,
            child_id,
            event_type,
            subject.strip(),
            ts.astimezone(timezone.utc).isoformat(),
            str(duration_sec),
            policy_id,
        ]
    )
    return hashlib.sha256(payload.encode()).hexdigest()


def _event_payloads_equal(existing: Event, data: EventCreateRequest, event_ts: datetime) -> bool:
    """Compare the logical event payload of an existing event against a new request.

    Only fields that define the logical event are compared; the internal id
    and idempotency key are excluded. ``ts`` is compared as the normalized
    UTC datetime used for storage.
    """
    return (
        existing.device_id == data.device_id
        and existing.child_id == data.child_id
        and existing.type == data.type
        and _subjects_match(existing, data.subject)
        and existing.duration_sec == data.duration_sec
        and existing.policy_id == data.policy_id
        and existing.ts == event_ts
    )


@router.post(
    "",
    response_model=EventResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Ingest a single telemetry event (Agent)",
)
def ingest_event(
    request: Request,
    data: EventCreateRequest,
    device: Device = Depends(get_current_device),
    db: Session = Depends(get_db),
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
) -> EventResponse:
    """Ingest a single event.

    Authentication: Bearer Device Token.
    Ownership: event.device_id must match the authenticated device and
    event.child_id must match the device's child.
    Idempotency: Idempotency-Key header (or content hash) prevents duplicates on retry.
    """
    # Ownership: device_id in payload must match authenticated device
    if data.device_id != device.id:
        raise HTTPException(status_code=403, detail="Event device_id does not match authenticated device")
    if device.pending_data_wipe_at is not None:
        raise HTTPException(
            status_code=409,
            detail="Device data wipe is pending; event ingestion is temporarily blocked",
        )

    # Ownership: child_id must match the device's child
    if data.child_id != device.child_id:
        raise HTTPException(status_code=403, detail="Event child_id does not match device's child")

    # Timestamp validation: reject timestamps in the future (beyond clock skew tolerance)
    event_ts = data.ts
    if event_ts.tzinfo is None:
        event_ts = event_ts.replace(tzinfo=timezone.utc)
    now = datetime.now(timezone.utc)
    if event_ts > now + timedelta(seconds=MAX_FUTURE_SKEW_SECONDS):
        raise HTTPException(status_code=422, detail="Event timestamp must not be in the future")

    # policy_id must belong to the same child (prevent cross-child policy spoofing)
    policy = db.get(Policy, data.policy_id)
    if not policy or policy.child_id != device.child_id:
        raise HTTPException(status_code=422, detail="policy_id does not belong to this child")

    # Idempotency: explicit key takes precedence, scoped to the authenticated
    # device so one device can never resolve another device's key.
    if idempotency_key:
        existing = db.execute(
            select(Event).where(
                Event.idempotency_key == idempotency_key,
                Event.device_id == device.id,
            )
        ).scalar_one_or_none()
        if existing:
            if _event_payloads_equal(existing, data, event_ts):
                # Identical retry: return the existing event (200, not 201).
                return JSONResponse(
                    status_code=200,
                    content=_event_to_response(existing).model_dump(),
                )
            # Same key, different payload: deterministic client error.
            raise HTTPException(
                status_code=409,
                detail="Idempotency key already used with a different payload",
            )

    # Fallback duplicate detection by content (no idempotency key).
    # Match on the blind index for encrypted events, or plaintext subject for
    # legacy rows with a NULL blind index. Never compare plaintext on write.
    incoming_idx = subject_blind_index(data.subject.strip())
    existing = db.execute(
        select(Event).where(
            and_(
                Event.device_id == data.device_id,
                Event.child_id == data.child_id,
                Event.type == data.type,
                or_(
                    Event.subject_blind_index == incoming_idx,
                    and_(
                        Event.subject_blind_index.is_(None),
                        Event.subject == data.subject.strip(),
                    ),
                ),
                Event.duration_sec == data.duration_sec,
                Event.policy_id == data.policy_id,
                Event.ts == event_ts,
            )
        )
    ).scalar_one_or_none()
    if existing:
        return JSONResponse(status_code=200, content=_event_to_response(existing).model_dump())

    event = Event(
        ts=event_ts,
        device_id=data.device_id,
        child_id=data.child_id,
        type=data.type,
        subject=data.subject.strip(),
        duration_sec=data.duration_sec,
        policy_id=data.policy_id,
        idempotency_key=idempotency_key,
    )
    db.add(event)
    try:
        db.flush()
        db.refresh(event)
    except IntegrityError:
        # A concurrent request won the uniqueness race on
        # (device_id, idempotency_key). Roll back the failed insert and
        # resolve against the now-visible existing row.
        db.rollback()
        existing = None
        if idempotency_key:
            existing = db.execute(
                select(Event).where(
                    Event.idempotency_key == idempotency_key,
                    Event.device_id == device.id,
                )
            ).scalar_one_or_none()
        if existing and _event_payloads_equal(existing, data, event_ts):
            return JSONResponse(
                status_code=200,
                content=_event_to_response(existing).model_dump(),
            )
        raise HTTPException(
            status_code=409,
            detail="Idempotency key already used with a different payload",
        )

    # Audit log: parent_id is the child's parent (ownership chain)
    child = db.get(Child, data.child_id)
    parent_id = child.parent_id if child else None
    create_audit_log(
        db, request, parent_id,
        action=AuditAction.EVENT_INGESTED,
        target_type="event",
        target_id=str(event.id),
        child_id=data.child_id,
        # Do not persist the plaintext subject in the audit log; store only the
        # deterministic blind index (no plaintext exposure).
        new_value={"event_id": event.id, "type": event.type, "subject_blind_index": event.subject_blind_index},
    )
    db.commit()

    return _event_to_response(event)


@router.post(
    "/batch",
    response_model=List[EventResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Ingest a batch of telemetry events (Agent)",
)
def ingest_events_batch(
    request: Request,
    data: EventBatchRequest,
    device: Device = Depends(get_current_device),
    db: Session = Depends(get_db),
) -> List[EventResponse]:
    """Ingest a batch of events. Each event is validated for ownership and deduplicated.

    Idempotency note: this endpoint does not accept an Idempotency-Key header
    and does not apply per-event idempotency keys. Each event is deduplicated
    within this request by content hash and validated against device ownership.
    Cross-request idempotency (retries of the whole batch) is not supported;
    callers should use POST /events with an Idempotency-Key when idempotent
    single-event ingestion is required. Ownership and integrity checks still
    apply to every event in the batch.
    """
    if device.pending_data_wipe_at is not None:
        raise HTTPException(
            status_code=409,
            detail="Device data wipe is pending; event ingestion is temporarily blocked",
        )

    results: List[EventResponse] = []
    for event_data in data.events:
        # Ownership checks
        if event_data.device_id != device.id:
            raise HTTPException(status_code=403, detail="Event device_id does not match authenticated device")
        if event_data.child_id != device.child_id:
            raise HTTPException(status_code=403, detail="Event child_id does not match device's child")

        event_ts = event_data.ts
        if event_ts.tzinfo is None:
            event_ts = event_ts.replace(tzinfo=timezone.utc)
        now = datetime.now(timezone.utc)
        if event_ts > now + timedelta(seconds=MAX_FUTURE_SKEW_SECONDS):
            raise HTTPException(status_code=422, detail="Event timestamp must not be in the future")

        policy = db.get(Policy, event_data.policy_id)
        if not policy or policy.child_id != device.child_id:
            raise HTTPException(status_code=422, detail="policy_id does not belong to this child")

        incoming_idx = subject_blind_index(event_data.subject.strip())
        existing = db.execute(
            select(Event).where(
                and_(
                    Event.device_id == event_data.device_id,
                    Event.child_id == event_data.child_id,
                    Event.type == event_data.type,
                    or_(
                        Event.subject_blind_index == incoming_idx,
                        and_(
                            Event.subject_blind_index.is_(None),
                            Event.subject == event_data.subject.strip(),
                        ),
                    ),
                    Event.duration_sec == event_data.duration_sec,
                    Event.policy_id == event_data.policy_id,
                    Event.ts == event_ts,
                )
            )
        ).scalar_one_or_none()
        if existing:
            results.append(_event_to_response(existing))
            continue

        event = Event(
            ts=event_ts,
            device_id=event_data.device_id,
            child_id=event_data.child_id,
            type=event_data.type,
            subject=event_data.subject.strip(),
            duration_sec=event_data.duration_sec,
            policy_id=event_data.policy_id,
        )
        db.add(event)
        db.flush()
        results.append(_event_to_response(event))

    db.commit()
    return results


@router.get(
    "",
    response_model=EventListResponse,
    summary="List events for a child (Dashboard, paginated)",
)
def list_events(
    request: Request,
    child_id: str = Query(..., description="Child ID to filter events"),
    event_type: Optional[str] = Query(default=None, alias="type", description="Filter by event type"),
    start_date: Optional[datetime] = Query(default=None, description="Start date (ISO 8601)"),
    end_date: Optional[datetime] = Query(default=None, description="End date (ISO 8601)"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> EventListResponse:
    """List events. Parent must own the child."""
    _, parent = auth

    try:
        child = get_child_for_parent(db, child_id, parent.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Child not found")

    query = select(Event).where(Event.child_id == child_id)
    count_query = select(func.count(Event.id)).where(Event.child_id == child_id)

    if event_type:
        query = query.where(Event.type == event_type)
        count_query = count_query.where(Event.type == event_type)
    if start_date:
        query = query.where(Event.ts >= start_date)
        count_query = count_query.where(Event.ts >= start_date)
    if end_date:
        query = query.where(Event.ts <= end_date)
        count_query = count_query.where(Event.ts <= end_date)

    query = query.order_by(Event.ts.desc())
    query = query.offset((page - 1) * page_size).limit(page_size)

    events = db.execute(query).scalars().all()
    total = db.execute(count_query).scalar() or 0

    return EventListResponse(
        events=[_event_to_response(e) for e in events],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/{event_id}",
    response_model=EventResponse,
    summary="Get event details by ID",
)
def get_event(
    event_id: int,
    child_id: str = Query(..., description="Child ID for ownership validation"),
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> EventResponse:
    """Get event detail. Parent must own the child."""
    _, parent = auth

    try:
        child = get_child_for_parent(db, child_id, parent.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Child not found")

    event = db.execute(
        select(Event).where(Event.id == event_id, Event.child_id == child_id)
    ).scalar_one_or_none()

    if not event:
        raise HTTPException(status_code=404, detail="Event not found")

    return _event_to_response(event)
