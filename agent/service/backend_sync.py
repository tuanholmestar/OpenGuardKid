"""Backend sync helpers matching TV2's completed /events, /commands, and /access-requests APIs."""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlencode

from agent.core.http_client import (
    AgentAPIError,
    AgentConnectionError,
    AgentHTTPError,
    AgentTimeoutError,
    HTTPClient,
)
from agent.core.logging import get_logger

logger = get_logger("backend_sync")


# Exact EventType literals accepted by backend/app/schemas/events.py
BACKEND_EVENT_TYPES = {
    "app_start",
    "app_stop",
    "domain_query",
    "blocked_app",
    "blocked_domain",
    "quota_warning",
    "locked",
    "unlock_request",
    "override_granted",
}

# Map internal agent event types to backend EventType literals
EVENT_TYPE_MAP: Dict[str, str] = {
    "app_usage": "app_start",
    "app_start": "app_start",
    "app_stop": "app_stop",
    "domain_query": "domain_query",
    "blocked_app": "blocked_app",
    "blocked_domain": "blocked_domain",
    "usage_warning": "quota_warning",
    "quota_reached": "quota_warning",
    "grace_period_started": "quota_warning",
    "grace_period_elapsed": "quota_warning",
    "quota_warning": "quota_warning",
    "schedule_closed": "blocked_app",
    "dns_tamper": "blocked_domain",
    "policy_violation": "blocked_domain",
    "locked": "locked",
    "unlock_request": "unlock_request",
    "override_granted": "override_granted",
}


def parse_iso_utc(raw: Optional[str]) -> Optional[datetime]:
    """Parse an ISO-8601 timestamp string into a timezone-aware UTC datetime."""
    if not raw or not isinstance(raw, str):
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    try:
        parsed = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def map_event_to_backend_payload(
    event: Dict[str, Any],
    *,
    default_policy_id: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Convert a local SQLite event row into a strict 7-field backend `EventCreateRequest`.

    Returns None for local-only diagnostic events that should not be uploaded to `/events`.
    """
    raw_type = str(event.get("type", "")).strip()
    if raw_type == "device_state":
        if str(event.get("subject", "")).strip().lower() == "locked":
            backend_type = "locked"
        else:
            return None
    else:
        backend_type = EVENT_TYPE_MAP.get(raw_type)
        if not backend_type or backend_type not in BACKEND_EVENT_TYPES:
            return None

    policy_id = str(event.get("policy_id") or default_policy_id or "").strip()
    if not policy_id:
        return None

    subject = str(event.get("subject") or raw_type).strip()[:255]
    if not subject:
        subject = backend_type

    device_id = str(event.get("device_id", "")).strip()[:64]
    child_id = str(event.get("child_id", "")).strip()[:64]
    if not device_id or not child_id:
        return None

    return {
        "ts": event["ts"],
        "device_id": device_id,
        "child_id": child_id,
        "type": backend_type,
        "subject": subject,
        "duration_sec": max(0, int(event.get("duration_sec", 0) or 0)),
        "policy_id": policy_id[:64],
    }


@dataclass
class CommandState:
    """Tracks live remote-command state applied to the Windows Agent."""

    is_locked: bool = False
    lock_message: Optional[str] = None
    paused_until: Optional[datetime] = None
    bonus_minutes_today: int = 0
    bonus_date: Optional[date] = None

    def is_paused(self, now: datetime) -> bool:
        if self.paused_until is None:
            return False
        now_utc = (
            now.astimezone(timezone.utc)
            if now.tzinfo is not None
            else now.replace(tzinfo=timezone.utc)
        )
        paused_utc = (
            self.paused_until.astimezone(timezone.utc)
            if self.paused_until.tzinfo is not None
            else self.paused_until.replace(tzinfo=timezone.utc)
        )
        return now_utc < paused_utc

    def expire_pause_if_needed(self, now: datetime) -> bool:
        """Clear `paused_until` if `now >= paused_until`. Returns True if expired."""
        if self.paused_until is None:
            return False
        if not self.is_paused(now):
            self.paused_until = None
            return True
        return False

    def effective_bonus_minutes(self, local_date: date) -> int:
        if self.bonus_date != local_date:
            return 0
        return max(0, self.bonus_minutes_today)

    def apply_command(
        self,
        command: Dict[str, Any],
        now: datetime,
        *,
        local_date: Optional[date] = None,
    ) -> str:
        """Apply a backend command dict (`lock`, `unlock`, `bonus_15m`, `pause_2h`, `wipe_cache`)."""
        cmd_type = str(
            command.get("command_type") or command.get("command") or ""
        ).strip().lower()
        params = command.get("parameters") if isinstance(command.get("parameters"), dict) else {}
        message = params.get("message") or command.get("message")

        if cmd_type == "lock":
            self.is_locked = True
            self.lock_message = str(message)[:255] if message else "Thiết bị đã bị phụ huynh khóa."
            self.paused_until = None
            return "lock"

        if cmd_type == "unlock":
            self.is_locked = False
            self.lock_message = None
            self.paused_until = None
            return "unlock"

        if cmd_type == "pause_2h":
            raw_until = params.get("paused_until") or command.get("paused_until")
            parsed_until = parse_iso_utc(raw_until) if isinstance(raw_until, str) else None
            if parsed_until is not None:
                self.paused_until = parsed_until
            else:
                now_utc = (
                    now.astimezone(timezone.utc)
                    if now.tzinfo is not None
                    else now.replace(tzinfo=timezone.utc)
                )
                self.paused_until = now_utc + timedelta(hours=2)
            return "pause_2h"

        if cmd_type == "bonus_15m":
            target_date = local_date or now.date()
            if self.bonus_date != target_date:
                self.bonus_date = target_date
                self.bonus_minutes_today = 0
            self.bonus_minutes_today += 15
            return "bonus_15m"

        if cmd_type == "wipe_cache":
            return "wipe_cache"

        return "unknown"


@dataclass
class EventUploadResult:
    """Summary of uploading pending events to POST /events."""

    synced_ids: List[int] = field(default_factory=list)
    skipped_local_ids: List[int] = field(default_factory=list)
    failed_count: int = 0
    error: Optional[str] = None


async def upload_pending_events(
    http_client: HTTPClient,
    device_token: str,
    events: List[Dict[str, Any]],
    *,
    default_policy_id: Optional[str] = None,
) -> EventUploadResult:
    """Upload pending local events to POST /events with per-event Idempotency-Key."""
    result = EventUploadResult()
    if not device_token or not events:
        return result

    to_send: List[Tuple[int, Dict[str, Any]]] = []
    for event in events:
        event_id = int(event["event_id"])
        payload = map_event_to_backend_payload(event, default_policy_id=default_policy_id)
        if payload is None:
            # Local-only diagnostic event (e.g. heartbeat_failed) — mark locally handled
            # only if it's not waiting for a policy_id.
            raw_type = str(event.get("type", "")).strip()
            if raw_type not in EVENT_TYPE_MAP and not (
                raw_type == "device_state"
                and str(event.get("subject", "")).strip().lower() == "locked"
            ):
                result.skipped_local_ids.append(event_id)
            continue
        to_send.append((event_id, payload))

    if not to_send:
        return result

    try:
        async with http_client as client:
            for event_id, payload in to_send:
                idempotency_key = f"{payload['device_id']}:{event_id}"
                try:
                    await client.post(
                        "/events",
                        json_data=payload,
                        device_token=device_token,
                        extra_headers={"Idempotency-Key": idempotency_key},
                    )
                    result.synced_ids.append(event_id)
                except AgentAPIError as error:
                    if error.status_code in (409, 422):
                        # Conflict or unrecoverable validation mismatch; skip blocking queue
                        logger.warning(
                            "Event %d rejected by backend (%s): %s",
                            event_id,
                            error.status_code,
                            error,
                        )
                        result.failed_count += 1
                        result.error = str(error)
                    else:
                        result.failed_count += 1
                        result.error = str(error)
                        break
    except (AgentConnectionError, AgentTimeoutError, AgentHTTPError) as error:
        logger.warning("Event upload interrupted: %s", error)
        result.failed_count += len(to_send) - len(result.synced_ids)
        result.error = str(error)

    return result


async def acknowledge_command(
    http_client: HTTPClient,
    device_token: str,
    command_id: str,
) -> bool:
    """Call POST /commands/{command_id}/ack to confirm command execution."""
    if not device_token or not command_id:
        return False
    try:
        async with http_client as client:
            await client.post(
                f"/commands/{command_id}/ack",
                json_data={},
                device_token=device_token,
            )
        logger.info("Acknowledged backend command %s", command_id)
        return True
    except (AgentConnectionError, AgentTimeoutError, AgentAPIError, AgentHTTPError) as error:
        logger.warning("Failed to acknowledge command %s: %s", command_id, error)
        return False


async def submit_access_request(
    http_client: HTTPClient,
    device_token: str,
    *,
    child_id: str,
    device_id: str,
    request_type: str,
    requested_value: str,
    reason: str,
) -> Tuple[bool, Optional[Dict[str, Any]], Optional[str]]:
    """Submit a child access request (`extra_time` or `false_positive`) to POST /access-requests."""
    if not device_token:
        return False, None, "Agent chưa được ghép nối (thiếu device token)."
    if request_type not in ("extra_time", "false_positive"):
        return False, None, "request_type phải là 'extra_time' hoặc 'false_positive'."

    query = urlencode(
        {
            "child_id": child_id,
            "device_id": device_id,
            "request_type": request_type,
            "requested_value": requested_value[:120],
            "reason": reason[:500],
        }
    )
    try:
        async with http_client as client:
            response = await client.post(
                f"/access-requests?{query}",
                json_data={},
                device_token=device_token,
            )
        return True, response, None
    except (AgentConnectionError, AgentTimeoutError, AgentAPIError, AgentHTTPError) as error:
        logger.warning("Failed to submit access request: %s", error)
        return False, None, str(error)


async def fetch_device_access_requests(
    http_client: HTTPClient,
    device_token: str,
) -> Tuple[bool, Optional[List[Dict[str, Any]]], Optional[str]]:
    """Fetch the authenticated device's own access-request statuses (GET /access-requests/device/status).

    Returns (ok, requests, error). On any failure (timeout/connection/API error)
    returns ok=False so callers can skip this cycle without crashing or
    notifying. The endpoint scopes results to the authenticated device, so the
    agent only ever observes its own requests.
    """
    if not device_token:
        return False, None, "Agent chưa được ghép nối (thiếu device token)."
    try:
        async with http_client as client:
            response = await client.get(
                "/access-requests/device/status",
                device_token=device_token,
            )
    except (AgentConnectionError, AgentTimeoutError, AgentAPIError, AgentHTTPError) as error:
        logger.warning("Failed to fetch device access-request status: %s", error)
        return False, None, str(error)

    if not isinstance(response, dict):
        return False, None, "Phản hồi backend không hợp lệ (không phải JSON object)."
    requests_list = response.get("requests")
    if requests_list is None and response == {}:
        # Tolerant of empty/placeholder responses in tests and older gateways.
        requests_list = []
    if not isinstance(requests_list, list):
        return False, None, "Phản hồi backend không hợp lệ (thiểu 'requests' là danh sách)."
    return True, requests_list, None


async def fetch_app_groups(
    http_client: HTTPClient,
    device_token: str,
) -> Optional[List[Dict[str, Any]]]:
    """Fetch active custom app groups from GET /api/agent/app-groups.

    Returns a list of group dicts on HTTP 200, or ``None`` if unpaired,
    endpoint is unavailable (404 on older backends), connection/timeout fails,
    or the payload does not contain a ``groups`` list.
    """
    if not device_token or not http_client:
        return None
    try:
        async with http_client as client:
            response = await client.get(
                "/api/agent/app-groups",
                device_token=device_token,
            )
    except (AgentConnectionError, AgentTimeoutError, AgentAPIError, AgentHTTPError) as error:
        logger.warning("Failed to fetch app groups: %s", error)
        return None

    if isinstance(response, list):
        return [item for item in response if isinstance(item, dict)]
    if not isinstance(response, dict):
        logger.warning("Invalid /api/agent/app-groups payload (expected dict or list)")
        return None
    if "groups" not in response:
        return None
    groups = response.get("groups")
    if not isinstance(groups, list):
        logger.warning("Invalid /api/agent/app-groups payload ('groups' is not a list)")
        return None
    return [item for item in groups if isinstance(item, dict)]

