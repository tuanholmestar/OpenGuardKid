"""Reports API routes for the Dashboard."""

import csv
import io
import json
import re
import secrets
from fastapi import APIRouter, Depends, Query, HTTPException, Request, Response
from sqlalchemy import select, func, and_, case, extract, delete, or_
from sqlalchemy.orm import Session
from datetime import datetime, date, timezone, timedelta
from typing import Optional, List, Dict, Any

from backend.app.core.database import get_db
from backend.app.models import Event, Child, Policy, Device, AccessRequest, Command
from backend.app.api.auth import get_current_parent, require_csrf
from backend.app.api.children import get_effective_bonus_today_min
from backend.app.services.ownership import get_child_for_parent, OwnershipError
from backend.app.core.crypto import decrypt_sensitive
from backend.app.services.event_subject_crypto import decrypt_subject
from backend.app.services.retention import run_retention
from backend.app.services.audit_log import (
    create_audit_log,
    get_audit_log_plaintext,
    get_audit_logs,
    get_audit_logs_for_child,
    redact_sensitive_for_child_view,
)
from backend.app.schemas.audit_log import AuditAction

router = APIRouter(prefix="/reports", tags=["Reports"])

AuthTuple = tuple["AuthService", "Parent"]

_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "\n")


def sanitize_csv_cell(value: Any) -> str:
    """Neutralize spreadsheet formula / DDE triggers (=, +, -, @, tab, CR/LF).

    Note: All `/reports/*` endpoints return JSON (`application/json`). This helper
    is provided as a defense-in-depth sanitizer for any server-side CSV export so
    untrusted telemetry subjects or profile strings can never execute formulas in
    Excel / LibreOffice Calc / Google Sheets.
    """
    if value is None:
        return ""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    text = str(value)
    if not text:
        return ""
    stripped = text.lstrip(" \t\r\n")
    if text.startswith(_CSV_FORMULA_PREFIXES) or stripped.startswith(("=", "+", "-", "@")):
        return f"'{text}"
    return text


def _decrypt_child_name(child: Child) -> str:
    """Decrypt child name from AES-GCM encrypted column (Task A).

    Prefers name_encrypted, falls back to plaintext for legacy un-backfilled rows.
    """
    from backend.app.core.crypto import decrypt_sensitive

    if child.name_encrypted is not None:
        return decrypt_sensitive(child.name_encrypted)
    return child.name or ""


def _decrypt_child_age(child: Child) -> int | None:
    """Decrypt child age from AES-GCM encrypted column (Task A)."""
    from backend.app.core.crypto import decrypt_sensitive

    if child.age_encrypted is not None:
        return int(decrypt_sensitive(child.age_encrypted))
    return child.age


def _parse_audit_value(v):
    """Parse audit value JSON string/dict safely (used for decrypted values)."""
    if v is None:
        return None
    if isinstance(v, dict):
        return v
    if isinstance(v, str):
        try:
            parsed = json.loads(v)
            if isinstance(parsed, str):
                return {"value": parsed}
            return parsed
        except json.JSONDecodeError:
            return {"value": v}
    return v


def _parse_date(value: Optional[str]) -> Optional[date]:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value).date()
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid date format, use ISO 8601")


@router.get(
    "/usage/daily",
    summary="Daily usage report per child (minutes)",
)
def usage_daily(
    child_id: str = Query(..., description="Child ID"),
    start_date: Optional[str] = Query(default=None),
    end_date: Optional[str] = Query(default=None),
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    _, parent = auth
    try:
        child = get_child_for_parent(db, child_id, parent.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Child not found")

    d_start = _parse_date(start_date)
    d_end = _parse_date(end_date)

    query = select(
        func.strftime("%Y-%m-%d", Event.ts).label("day"),
        func.sum(Event.duration_sec).label("duration_sec"),
        func.count(Event.id).label("event_count"),
    ).where(Event.child_id == child_id, Event.type == "app_start")

    if d_start:
        query = query.where(Event.ts >= datetime(d_start.year, d_start.month, d_start.day, tzinfo=timezone.utc))
    if d_end:
        query = query.where(Event.ts < datetime(d_end.year, d_end.month, d_end.day, tzinfo=timezone.utc) + timedelta(days=1))

    query = query.group_by(func.strftime("%Y-%m-%d", Event.ts)).order_by(func.strftime("%Y-%m-%d", Event.ts))

    rows = db.execute(query).all()
    return {
        "child_id": child_id,
        "daily_usage": [
            {
                "day": row.day,
                "duration_min": round((row.duration_sec or 0) / 60, 2),
                "event_count": row.event_count,
            }
            for row in rows
        ],
    }


@router.get(
    "/usage/weekly",
    summary="Weekly usage report per child (minutes)",
)
def usage_weekly(
    child_id: str = Query(..., description="Child ID"),
    start_date: Optional[str] = Query(default=None),
    end_date: Optional[str] = Query(default=None),
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    _, parent = auth
    try:
        child = get_child_for_parent(db, child_id, parent.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Child not found")

    d_start = _parse_date(start_date)
    d_end = _parse_date(end_date)

    query = select(
        func.strftime("%Y-%W", Event.ts).label("week"),
        func.sum(Event.duration_sec).label("duration_sec"),
        func.count(Event.id).label("event_count"),
    ).where(Event.child_id == child_id, Event.type == "app_start")

    if d_start:
        query = query.where(Event.ts >= datetime(d_start.year, d_start.month, d_start.day, tzinfo=timezone.utc))
    if d_end:
        query = query.where(Event.ts < datetime(d_end.year, d_end.month, d_end.day, tzinfo=timezone.utc) + timedelta(days=1))

    query = query.group_by(func.strftime("%Y-%W", Event.ts)).order_by(func.strftime("%Y-%W", Event.ts))

    rows = db.execute(query).all()
    return {
        "child_id": child_id,
        "weekly_usage": [
            {
                "week": row.week,
                "duration_min": round((row.duration_sec or 0) / 60, 2),
                "event_count": row.event_count,
            }
            for row in rows
        ],
    }


def _decrypt_subject_or_none(event) -> Optional[str]:
    if event.subject_encrypted:
        try:
            return decrypt_subject(event.subject_encrypted)
        except Exception:
            return None
    # Legacy row with plaintext subject retained (NULL blind index, pending backfill).
    return event.subject


def _top_subject_groups(
    db: Session,
    child_id: str,
    types: List[str],
    d_start: Optional[date],
    d_end: Optional[date],
    order_by_duration: bool,
    limit: int = 10,
) -> List[Dict[str, Any]]:
    """Aggregate subjects by blind index (never by plaintext subject).

    Encrypted rows group by their deterministic HMAC blind index. Rows with a
    NULL blind index (legacy/unindexed) are kept as SEPARATE single-row groups so
    they can never merge unrelated subjects into one bucket.
    """
    date_filters = []
    if d_start:
        date_filters.append(Event.ts >= datetime(d_start.year, d_start.month, d_start.day, tzinfo=timezone.utc))
    if d_end:
        date_filters.append(Event.ts < datetime(d_end.year, d_end.month, d_end.day, tzinfo=timezone.utc) + timedelta(days=1))

    enc_where = [Event.child_id == child_id, Event.type.in_(types), Event.subject_blind_index.isnot(None), *date_filters]
    if order_by_duration:
        agg = (
            select(
                Event.subject_blind_index.label("idx"),
                func.sum(Event.duration_sec).label("val"),
                func.count(Event.id).label("cnt"),
            )
            .where(*enc_where)
            .group_by(Event.subject_blind_index)
            .order_by(func.sum(Event.duration_sec).desc())
            .limit(limit)
        )
    else:
        agg = (
            select(
                Event.subject_blind_index.label("idx"),
                func.sum(Event.duration_sec).label("val"),
                func.count(Event.id).label("cnt"),
            )
            .where(*enc_where)
            .group_by(Event.subject_blind_index)
            .order_by(func.count(Event.id).desc())
            .limit(limit)
        )
    rows = db.execute(agg).all()
    idxs = [r.idx for r in rows]

    labels: Dict[str, str] = {}
    if idxs:
        for idx, enc in db.execute(
            select(Event.subject_blind_index, Event.subject_encrypted).where(Event.subject_blind_index.in_(idxs))
        ).all():
            if idx in idxs and idx not in labels and enc:
                labels[idx] = decrypt_subject(enc)

    groups: List[Dict[str, Any]] = []
    for r in rows:
        groups.append({"label": labels.get(r.idx, "(unavailable)"), "val": r.val or 0, "count": r.cnt})

    # NULL blind-index rows: each its own group (no merging of unrelated subjects).
    null_where = [Event.child_id == child_id, Event.type.in_(types), Event.subject_blind_index.is_(None), *date_filters]
    null_rows = db.execute(
        select(Event.id, Event.subject, Event.subject_encrypted, Event.duration_sec).where(*null_where)
    ).all()
    for r in null_rows:
        label = _decrypt_subject_or_none(r) or "(unavailable)"
        groups.append({"label": label, "val": r.duration_sec or 0, "count": 1})

    if order_by_duration:
        groups.sort(key=lambda g: g["val"], reverse=True)
    else:
        groups.sort(key=lambda g: g["count"], reverse=True)
    return groups[:limit]


@router.get(
    "/top-apps",
    summary="Top 10 applications by usage duration",
)
def top_apps(
    child_id: str = Query(..., description="Child ID"),
    start_date: Optional[str] = Query(default=None),
    end_date: Optional[str] = Query(default=None),
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    _, parent = auth
    try:
        child = get_child_for_parent(db, child_id, parent.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Child not found")

    d_start = _parse_date(start_date)
    d_end = _parse_date(end_date)

    groups = _top_subject_groups(db, child_id, ["app_start"], d_start, d_end, order_by_duration=True, limit=10)
    return {
        "child_id": child_id,
        "top_apps": [
            {"app": g["label"], "duration_min": round((g["val"] or 0) / 60, 2), "count": g["count"]}
            for g in groups
        ],
    }


@router.get(
    "/top-domains",
    summary="Top 10 domains by query count",
)
def top_domains(
    child_id: str = Query(..., description="Child ID"),
    start_date: Optional[str] = Query(default=None),
    end_date: Optional[str] = Query(default=None),
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    _, parent = auth
    try:
        child = get_child_for_parent(db, child_id, parent.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Child not found")

    d_start = _parse_date(start_date)
    d_end = _parse_date(end_date)

    groups = _top_subject_groups(db, child_id, ["domain_query", "blocked_domain"], d_start, d_end, order_by_duration=False, limit=10)
    return {
        "child_id": child_id,
        "top_domains": [
            {"domain": g["label"], "count": g["count"]}
            for g in groups
        ],
    }


@router.get(
    "/blocked-count",
    summary="Count of blocked events (apps and domains)",
)
def blocked_count(
    child_id: str = Query(..., description="Child ID"),
    start_date: Optional[str] = Query(default=None),
    end_date: Optional[str] = Query(default=None),
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    _, parent = auth
    try:
        child = get_child_for_parent(db, child_id, parent.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Child not found")

    d_start = _parse_date(start_date)
    d_end = _parse_date(end_date)

    query = select(func.count(Event.id)).where(
        Event.child_id == child_id,
        Event.type.in_(["blocked_app", "blocked_domain"]),
    )

    if d_start:
        query = query.where(Event.ts >= datetime(d_start.year, d_start.month, d_start.day, tzinfo=timezone.utc))
    if d_end:
        query = query.where(Event.ts < datetime(d_end.year, d_end.month, d_end.day, tzinfo=timezone.utc) + timedelta(days=1))

    total = db.execute(query).scalar() or 0
    return {"child_id": child_id, "blocked_count": total}


@router.get(
    "/quota-usage",
    summary="Quota usage vs active policy limits",
)
def quota_usage(
    child_id: str = Query(..., description="Child ID"),
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    _, parent = auth
    try:
        child = get_child_for_parent(db, child_id, parent.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Child not found")

    policy = db.execute(
        select(Policy).where(Policy.child_id == child_id, Policy.is_active == True)  # noqa: E712
    ).scalar_one_or_none()

    now = datetime.now(timezone.utc)
    today_start = datetime(now.year, now.month, now.day, tzinfo=timezone.utc)
    weekday = now.weekday()  # 0=Mon .. 6=Sun

    used_today_sec = db.execute(
        select(func.sum(Event.duration_sec)).where(
            Event.child_id == child_id,
            Event.type == "app_start",
            Event.ts >= today_start,
        )
    ).scalar() or 0

    if policy:
        base_limit_min = policy.weekday_limit_min if weekday < 5 else policy.weekend_limit_min
    else:
        base_limit_min = 0
    bonus_today_min = get_effective_bonus_today_min(child, now.date())
    limit_min = base_limit_min + bonus_today_min
    limit_sec = limit_min * 60

    return {
        "child_id": child_id,
        "policy_version": policy.version if policy else 0,
        "used_today_min": round(used_today_sec / 60, 2),
        "bonus_today_min": bonus_today_min,
        "limit_min": limit_min,
        "remaining_min": round(max(limit_sec - used_today_sec, 0) / 60, 2),
        "exceeded": used_today_sec > limit_sec,
    }


@router.get(
    "/child-activity",
    summary="Overall child activity summary",
)
def child_activity(
    child_id: str = Query(..., description="Child ID"),
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    _, parent = auth
    try:
        child = get_child_for_parent(db, child_id, parent.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Child not found")

    total_events = db.execute(
        select(func.count(Event.id)).where(Event.child_id == child_id)
    ).scalar() or 0

    by_type = db.execute(
        select(Event.type, func.count(Event.id)).where(Event.child_id == child_id).group_by(Event.type)
    ).all()

    last_event = db.execute(
        select(Event.ts).where(Event.child_id == child_id).order_by(Event.ts.desc()).limit(1)
    ).scalar_one_or_none()

    return {
        "child_id": child_id,
        "child_name": _decrypt_child_name(child),
        "total_events": total_events,
        "events_by_type": {row[0]: row[1] for row in by_type},
        "last_event_at": last_event.isoformat() if last_event else None,
    }


@router.get(
    "/device-status",
    summary="Device status overview for all children of parent",
)
def device_status(
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    _, parent = auth

    from backend.app.services.ownership import get_devices_for_parent
    devices = get_devices_for_parent(db, parent.id)

    now = datetime.now(timezone.utc)
    result = []
    for device in devices:
        online = False
        if device.last_seen_at:
            delta = now - device.last_seen_at
            online = delta < timedelta(minutes=5)
        result.append({
            "id": device.id,
            "child_id": device.child_id,
            "name": device.name,
            "online": online,
            "is_locked": device.is_locked,
            "is_active": device.is_active,
            "last_seen_at": device.last_seen_at.isoformat() if device.last_seen_at else None,
            "applied_policy_version": device.applied_policy_version,
        })

    return {"devices": result}


@router.get(
    "/unlock-requests",
    summary="Pending unlock / extra-time access requests",
)
def unlock_requests(
    child_id: Optional[str] = Query(default=None, description="Optional child ID filter"),
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    _, parent = auth

    query = select(AccessRequest).join(Child, AccessRequest.child_id == Child.id).where(Child.parent_id == parent.id)
    count_query = select(func.count(AccessRequest.id)).join(Child, AccessRequest.child_id == Child.id).where(Child.parent_id == parent.id)

    if child_id:
        try:
            get_child_for_parent(db, child_id, parent.id)
        except OwnershipError:
            raise HTTPException(status_code=404, detail="Child not found")
        query = query.where(AccessRequest.child_id == child_id)
        count_query = count_query.where(AccessRequest.child_id == child_id)

    query = query.order_by(AccessRequest.created_at.desc())

    rows = db.execute(query).scalars().all()
    total = db.execute(count_query).scalar() or 0

    return {
        "total": total,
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


@router.get(
    "/audit-history",
    summary="Audit history (alias to audit logs)",
)
def audit_history(
    action: Optional[str] = Query(default=None),
    child_id: Optional[str] = Query(default=None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    _, parent = auth

    filters: Dict[str, Any] = {}
    if action:
        filters["action"] = action

    is_child_view = getattr(parent, "role", "parent") == "child-view"
    if is_child_view:
        scoped_child_id = getattr(parent, "child_view_child_id", None)
        if not scoped_child_id:
            raise HTTPException(
                status_code=403,
                detail="Child view account is not bound to an assigned child",
            )
        if child_id is not None and child_id != scoped_child_id:
            raise HTTPException(
                status_code=403,
                detail="Child view is restricted to its assigned child",
            )
        logs, total = get_audit_logs_for_child(db, scoped_child_id, filters, page, page_size)
    else:
        if child_id:
            filters["child_id"] = child_id
        logs, total = get_audit_logs(db, parent.id, filters, page, page_size)

    def _serialize_val(raw):
        parsed = _parse_audit_value(raw)
        return redact_sensitive_for_child_view(parsed) if is_child_view else parsed

    return {
        "logs": [
            {
                "id": log.id,
                "actor": log.actor,
                "action": log.action,
                "target_type": log.target_type,
                "target_id": log.target_id,
                "old_value": _serialize_val(get_audit_log_plaintext(log)[0]),
                "new_value": _serialize_val(get_audit_log_plaintext(log)[1]),
                "created_at": log.created_at.isoformat() if log.created_at else None,
            }
            for log in logs
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get(
    "/export/csv",
    summary="Export child activity report as CSV (UTF-8 BOM, formula-injection safe)",
)
def export_report_csv(
    child_id: str = Query(..., description="Child ID"),
    days: int = Query(7, ge=1, le=90, description="Number of days to export (1..90)"),
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> Response:
    """Export recent activity telemetry for an authorized child as CSV.

    Supports both owning ``parent`` accounts (404 for foreign children) and
    delegated ``child-view`` accounts (403 for any child other than the bound child).
    Every cell is sanitized with ``sanitize_csv_cell()`` to neutralize spreadsheet
    formula / DDE injection.
    """
    _, parent = auth

    if getattr(parent, "role", "parent") == "child-view":
        scoped_child_id = getattr(parent, "child_view_child_id", None)
        if not scoped_child_id or child_id != scoped_child_id:
            raise HTTPException(
                status_code=403,
                detail="Child view is restricted to its assigned child",
            )
        child = db.get(Child, child_id)
        if child is None:
            raise HTTPException(status_code=404, detail="Child not found")
    else:
        try:
            child = get_child_for_parent(db, child_id, parent.id)
        except OwnershipError:
            raise HTTPException(status_code=404, detail="Child not found")

    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    events = db.execute(
        select(Event)
        .where(Event.child_id == child.id, Event.ts >= cutoff)
        .order_by(Event.ts.desc())
    ).scalars().all()

    child_name = _decrypt_child_name(child)

    buffer = io.StringIO()
    # UTF-8 BOM for proper Unicode display in Excel
    buffer.write("\ufeff")
    writer = csv.writer(buffer)
    writer.writerow(
        [
            sanitize_csv_cell("timestamp"),
            sanitize_csv_cell("child_name"),
            sanitize_csv_cell("device_id"),
            sanitize_csv_cell("type"),
            sanitize_csv_cell("subject"),
            sanitize_csv_cell("duration_sec"),
        ]
    )
    for ev in events:
        subject_text = _decrypt_subject_or_none(ev) or ""
        writer.writerow(
            [
                sanitize_csv_cell(ev.ts.isoformat() if ev.ts else ""),
                sanitize_csv_cell(child_name),
                sanitize_csv_cell(ev.device_id),
                sanitize_csv_cell(ev.type),
                sanitize_csv_cell(subject_text),
                sanitize_csv_cell(ev.duration_sec),
            ]
        )

    safe_child_id = re.sub(r"[^A-Za-z0-9_-]", "", child.id) or "child"
    csv_bytes = buffer.getvalue().encode("utf-8")
    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="openguard-report-{safe_child_id}.csv"',
        },
    )


@router.post(
    "/retention/run",
    summary="Run data retention: delete events older than 90 days",
    dependencies=[Depends(require_csrf)],
)
def run_data_retention(
    retention_days: int = Query(90, ge=1, description="Retention period in days"),
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Run data retention for the authenticated parent's children."""
    _, parent = auth
    deleted = run_retention(db, retention_days=retention_days, parent_id=parent.id)
    return {
        "deleted_events": deleted,
        "retention_days": retention_days,
    }


@router.delete(
    "/children/{child_id}/data",
    summary="Delete activity telemetry data for a specific child",
    dependencies=[Depends(require_csrf)],
)
def delete_child_data(
    request: Request,
    child_id: str,
    auth: AuthTuple = Depends(get_current_parent),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Delete all activity Event rows for a specific child owned by the authenticated parent."""
    _, parent = auth
    try:
        child = get_child_for_parent(db, child_id, parent.id)
    except OwnershipError:
        raise HTTPException(status_code=404, detail="Child not found")

    result = db.execute(delete(Event).where(Event.child_id == child.id))
    deleted_events = int(result.rowcount or 0)

    wipe_requested_at = datetime.now(timezone.utc)
    for device in child.devices:
        device.pending_data_wipe_at = wipe_requested_at
        if device.is_active:
            existing_pending_wipe = db.execute(
                select(Command).where(
                    Command.device_id == device.id,
                    Command.command_type == "wipe_cache",
                    Command.status == "pending",
                    or_(Command.expires_at.is_(None), Command.expires_at > wipe_requested_at),
                )
            ).scalar_one_or_none()
            if existing_pending_wipe is None:
                db.add(
                    Command(
                        id=secrets.token_urlsafe(24),
                        device_id=device.id,
                        command_type="wipe_cache",
                        status="pending",
                        parameters_json={
                            "child_id": child.id,
                            "requested_at": wipe_requested_at.isoformat(),
                        },
                        issued_by=parent.id,
                        expires_at=wipe_requested_at + timedelta(hours=24),
                    )
                )

    create_audit_log(
        db,
        request,
        parent.id,
        action=AuditAction.DELETE_CHILD_DATA,
        target_type="child",
        target_id=child.id,
        child_id=child.id,
        old_value={"child_id": child.id, "events_before_delete": deleted_events},
        new_value={"child_id": child.id, "deleted_events": deleted_events},
    )
    db.commit()

    return {
        "deleted_events": deleted_events,
        "child_id": child.id,
    }
