"""Heartbeat service for Windows Agent -> Backend communication."""

import platform
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional

from agent.core.http_client import (
    AgentAPIError,
    AgentConnectionError,
    AgentHTTPError,
    AgentTimeoutError,
    HTTPClient,
)
from agent.core.logging import get_logger

logger = get_logger("heartbeat")


@dataclass
class HeartbeatResult:
    """Result of a single POST /api/heartbeat request."""

    success: bool
    policy_version: int = 0
    policy_updated: bool = False
    commands: List[Dict[str, Any]] = field(default_factory=list)
    server_time: Optional[str] = None
    pending_data_wipe_at: Optional[str] = None
    paused_until: Optional[str] = None
    error: Optional[str] = None
    status_code: Optional[int] = None


def build_heartbeat_payload(
    *,
    policy_version: int = 0,
    used_today_min: Optional[int] = None,
    is_locked: Optional[bool] = None,
    lock_message: Optional[str] = None,
    paused_until: Optional[datetime] = None,
    agent_version: Optional[str] = None,
    os_version: Optional[str] = None,
    ip_address: Optional[str] = None,
    data_wipe_completed_at: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Build a payload strictly matching backend `HeartbeatRequest` (`extra='forbid'`)."""
    payload: Dict[str, Any] = {
        "policy_version": max(0, int(policy_version)),
    }
    if is_locked is not None:
        payload["is_locked"] = bool(is_locked)
    if lock_message is not None:
        payload["lock_message"] = str(lock_message)[:255]
    if paused_until is not None:
        payload["paused_until"] = paused_until.isoformat()
    if used_today_min is not None:
        payload["used_today_min"] = max(0, int(used_today_min))
    if agent_version is not None:
        payload["agent_version"] = str(agent_version)[:40]
    if os_version is not None:
        payload["os_version"] = str(os_version)[:80]
    else:
        payload["os_version"] = f"{platform.system()} {platform.release()}"[:80]
    if ip_address is not None:
        payload["ip_address"] = str(ip_address)[:45]
    if data_wipe_completed_at is not None:
        payload["data_wipe_completed_at"] = data_wipe_completed_at.isoformat()
    return payload


async def send_heartbeat(
    http_client: HTTPClient,
    device_token: str,
    *,
    policy_version: int = 0,
    used_today_min: Optional[int] = None,
    is_locked: Optional[bool] = None,
    lock_message: Optional[str] = None,
    paused_until: Optional[datetime] = None,
    agent_version: Optional[str] = None,
    os_version: Optional[str] = None,
    ip_address: Optional[str] = None,
    data_wipe_completed_at: Optional[datetime] = None,
) -> HeartbeatResult:
    """Send POST /api/heartbeat with Bearer device token and parse backend response."""
    if not device_token:
        return HeartbeatResult(success=False, error="Missing device token")

    payload = build_heartbeat_payload(
        policy_version=policy_version,
        used_today_min=used_today_min,
        is_locked=is_locked,
        lock_message=lock_message,
        paused_until=paused_until,
        agent_version=agent_version or http_client.agent_version,
        os_version=os_version,
        ip_address=ip_address,
        data_wipe_completed_at=data_wipe_completed_at,
    )

    try:
        async with http_client as client:
            response = await client.post(
                "/heartbeat",
                json_data=payload,
                device_token=device_token,
            )
    except AgentConnectionError as error:
        logger.warning("Heartbeat connection failed: %s", error)
        return HeartbeatResult(success=False, error=str(error), status_code=503)
    except AgentTimeoutError as error:
        logger.warning("Heartbeat timed out: %s", error)
        return HeartbeatResult(success=False, error=str(error), status_code=504)
    except AgentAPIError as error:
        logger.warning("Heartbeat API error (%s): %s", error.status_code, error)
        return HeartbeatResult(
            success=False,
            error=str(error),
            status_code=error.status_code,
        )
    except AgentHTTPError as error:
        logger.warning("Heartbeat HTTP error: %s", error)
        return HeartbeatResult(success=False, error=str(error))

    commands = response.get("commands")
    if not isinstance(commands, list):
        commands = []

    return HeartbeatResult(
        success=True,
        policy_version=int(response.get("policy_version", 0) or 0),
        policy_updated=bool(response.get("policy_updated", False)),
        commands=commands,
        server_time=response.get("server_time"),
        pending_data_wipe_at=response.get("pending_data_wipe_at"),
        paused_until=response.get("paused_until"),
    )
