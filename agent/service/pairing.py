"""Pairing service for agent-backend device enrollment."""

import asyncio
from dataclasses import dataclass
from typing import Optional
import weakref

from agent.config import AgentConfig, save_device_id, save_child_id, load_device_id, clear_pairing_data
from agent.core.http_client import HTTPClient, AgentAPIError, AgentConnectionError, AgentTimeoutError
from agent.core.logging import get_logger
from agent.storage.credentials import (
    save_device_token,
    load_device_token,
    save_refresh_token,
    load_refresh_token,
    delete_refresh_token,
    has_device_token,
    delete_device_token,
)

logger = get_logger("pairing")

_REFRESH_LOCKS: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock]" = (
    weakref.WeakKeyDictionary()
)


def _get_refresh_lock() -> asyncio.Lock:
    """Return a per-event-loop lock that serializes device token refreshes."""
    loop = asyncio.get_running_loop()
    lock = _REFRESH_LOCKS.get(loop)
    if lock is None:
        lock = asyncio.Lock()
        _REFRESH_LOCKS[loop] = lock
    return lock


@dataclass
class PairingResult:
    """Result of pairing operation."""
    success: bool
    device_id: Optional[str] = None
    device_token: Optional[str] = None
    refresh_token: Optional[str] = None
    child_id: Optional[str] = None
    error: Optional[str] = None
    error_code: Optional[int] = None


class PairingError(Exception):
    """Raised when pairing fails."""
    def __init__(self, message: str, code: Optional[int] = None):
        super().__init__(message)
        self.code = code


async def verify_pairing_code(
    http_client: HTTPClient,
    config: AgentConfig,
) -> PairingResult:
    """
    Verify pairing code with backend and store device token.

    Backend endpoint: POST /pairing/verify
    Request: { "child_id": str, "code": str }
    Response: { "device": {...}, "device_token": str, "state": {} }
    """
    logger.info("Starting pairing verification")

    # Validate config
    try:
        config.validate_for_pairing()
    except ValueError as e:
        return PairingResult(success=False, error=str(e))

    # Check if already paired
    existing_token = load_device_token()
    if existing_token:
        logger.warning("Device already paired; use re-pair flow to replace")
        return PairingResult(
            success=False,
            error="Device already paired. Delete existing credentials first.",
            error_code=409,
        )

    # Prepare request
    request_data = {
        "child_id": config.child_id,
        "code": config.pairing_code,
    }

    logger.debug("Sending pairing verification request")

    try:
        async with http_client:
            response = await http_client.post("/pairing/verify", request_data)
    except AgentTimeoutError as e:
        logger.error("Pairing request timed out")
        return PairingResult(success=False, error="Request timed out", error_code=408)
    except AgentConnectionError as e:
        logger.error("Pairing connection failed")
        return PairingResult(success=False, error="Cannot connect to backend", error_code=503)
    except AgentAPIError as e:
        logger.warning("Pairing API error: %s", e)
        return PairingResult(
            success=False,
            error=str(e),
            error_code=e.status_code,
        )
    except Exception as e:
        logger.error("Unexpected pairing error: %s", e)
        return PairingResult(success=False, error=f"Unexpected error: {e}", error_code=500)

    # Parse response
    try:
        device = response.get("device", {})
        device_token = response.get("device_token")
        refresh_token = response.get("refresh_token")
        device_id = device.get("id")
        child_id = device.get("child_id")

        if not device_token:
            logger.error("No device_token in pairing response")
            return PairingResult(success=False, error="Invalid response: missing device_token")

        if not device_id:
            logger.error("No device.id in pairing response")
            return PairingResult(success=False, error="Invalid response: missing device.id")

        if not child_id:
            logger.error("No child_id in pairing response")
            return PairingResult(success=False, error="Invalid response: missing child_id")

    except Exception as e:
        logger.error("Failed to parse pairing response: %s", e)
        return PairingResult(success=False, error=f"Invalid response format: {e}")

    # Save device token to DPAPI
    try:
        save_device_token(device_token)
        if refresh_token:
            save_refresh_token(refresh_token)
    except Exception as e:
        logger.error("Failed to save device token: %s", e)
        return PairingResult(success=False, error=f"Failed to store credentials: {e}")

    # Save device_id and child_id to config (non-sensitive)
    save_device_id(device_id)
    save_child_id(child_id)

    logger.info("Pairing successful: device_id=%s, child_id=%s", device_id, child_id)

    return PairingResult(
        success=True,
        device_id=device_id,
        device_token=device_token,
        refresh_token=refresh_token,
        child_id=child_id,
    )


async def check_pairing_status(config: AgentConfig) -> bool:
    """Check if device is already paired (has valid token)."""
    return has_device_token()


async def clear_pairing(config: AgentConfig) -> bool:
    """Clear all pairing data (for re-pairing)."""
    from agent.config import clear_pairing_data
    delete_device_token()
    delete_refresh_token()
    clear_pairing_data()
    logger.info("Pairing data cleared")
    return True


async def get_stored_device_token() -> Optional[str]:
    """Get stored device token for API authentication."""
    return load_device_token()


async def refresh_device_tokens(
    http_client: HTTPClient,
    stale_access_token: Optional[str] = None,
) -> PairingResult:
    """Refresh access and refresh tokens using device-bound refresh credentials.

    Serialized per event loop with an ``asyncio.Lock`` so concurrent 401
    responses never submit duplicate ``/pairing/refresh`` calls with an already
    rotated refresh token (which would trigger backend device revocation).

    Uses an independent HTTPClient instance for the refresh request so the
    shared client (and its in-flight TLS connection) used by the caller is not
    closed or clobbered by the refresh flow.
    """
    observed_access_token = (
        stale_access_token if stale_access_token is not None else load_device_token()
    )
    observed_refresh_token = load_refresh_token()

    async with _get_refresh_lock():
        device_id = load_device_id()
        current_access_token = load_device_token()
        current_refresh_token = load_refresh_token()

        # If another coroutine already rotated the stored token while we waited
        # (or before we entered with a known stale access token), reuse the fresh
        # token instead of re-submitting the old refresh token.
        if current_access_token and (
            (stale_access_token is not None and current_access_token != stale_access_token)
            or (
                observed_access_token is not None
                and current_access_token != observed_access_token
            )
            or (
                observed_refresh_token is not None
                and current_refresh_token is not None
                and current_refresh_token != observed_refresh_token
            )
        ):
            logger.debug("Skipping duplicate token refresh; stored token already rotated")
            return PairingResult(
                success=True,
                device_id=device_id,
                device_token=current_access_token,
                refresh_token=current_refresh_token,
            )

        if not device_id or not current_refresh_token:
            return PairingResult(success=False, error="Missing refresh credentials", error_code=401)

        # Independent client for refresh: avoids re-entering the caller's
        # HTTPClient context manager which would close the active client before
        # the original request retries.
        refresh_client = HTTPClient(
            base_url=http_client.base_url,
            timeout=http_client.timeout,
            agent_version=http_client.agent_version,
            tls_pins_sha256=http_client.tls_pins_sha256,
            env=http_client.env,
        )
        try:
            async with refresh_client:
                response = await refresh_client.post(
                    "/pairing/refresh",
                    {
                        "device_id": device_id,
                        "refresh_token": current_refresh_token,
                    },
                )
        except AgentAPIError as e:
            return PairingResult(success=False, error=str(e), error_code=e.status_code)
        except (AgentConnectionError, AgentTimeoutError) as e:
            return PairingResult(success=False, error=str(e), error_code=503)

        access_token = response.get("device_token")
        new_refresh_token = response.get("refresh_token")
        returned_device_id = response.get("device_id")
        if returned_device_id != device_id or not access_token or not new_refresh_token:
            return PairingResult(success=False, error="Invalid refresh response", error_code=401)

        save_device_token(access_token)
        save_refresh_token(new_refresh_token)
        return PairingResult(
            success=True,
            device_id=device_id,
            device_token=access_token,
            refresh_token=new_refresh_token,
        )