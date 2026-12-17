"""Policy synchronization service for GET /api/agent/policy with integrity verification."""

from dataclasses import dataclass, field
from typing import Any, Dict, Optional

from agent.config import AgentConfig
from agent.core.crypto import (
    CryptoError,
    PolicyVerifier,
    canonicalize_policy_for_verification,
    verify_checksum,
)
from agent.core.http_client import (
    AgentAPIError,
    AgentConnectionError,
    AgentHTTPError,
    AgentTimeoutError,
    HTTPClient,
)
from agent.core.logging import get_logger
from agent.core.policy import AgentPolicy

logger = get_logger("policy_sync")


@dataclass
class PolicySyncResult:
    """Result of fetching and validating active policy from Backend."""

    success: bool
    policy: Optional[AgentPolicy] = None
    policy_version: int = 0
    integrity: Dict[str, Any] = field(default_factory=dict)
    signature_verified: bool = False
    error: Optional[str] = None
    status_code: Optional[int] = None


def verify_and_parse_agent_policy(
    response_data: Dict[str, Any],
    config: AgentConfig,
    *,
    default_timezone: Optional[str] = None,
) -> PolicySyncResult:
    """Verify checksum/signature of GET /api/agent/policy response and parse AgentPolicy."""
    if not isinstance(response_data, dict) or not isinstance(response_data.get("policy"), dict):
        return PolicySyncResult(
            success=False,
            error="Invalid /api/agent/policy payload: missing 'policy' object",
        )

    policy_data = response_data["policy"]
    checksum = response_data.get("checksum")
    signature = response_data.get("signature")
    signature_algorithm = response_data.get("signature_algorithm")
    key_id = response_data.get("key_id")
    policy_version = int(response_data.get("policy_version", policy_data.get("version", 0)) or 0)

    signature_verified = False

    try:
        if config.ed25519_public_key_pem:
            if not checksum or not signature or not signature_algorithm:
                raise CryptoError("Missing checksum/signature fields for Ed25519 verification")
            verifier = PolicyVerifier(
                public_key_pem=config.ed25519_public_key_pem,
                expected_key_id=config.ed25519_key_id,
            )
            verifier.verify_policy(
                policy_data=policy_data,
                checksum=checksum,
                signature=signature,
                signature_algorithm=signature_algorithm,
                key_id=key_id,
            )
            signature_verified = True
        elif checksum:
            # In dev mode without Ed25519 public key, still verify SHA-256 checksum
            canonical = canonicalize_policy_for_verification(policy_data)
            if not verify_checksum(canonical, checksum):
                raise CryptoError("Policy checksum verification failed")
    except CryptoError as error:
        logger.error("Policy integrity verification failed: %s", error)
        return PolicySyncResult(
            success=False,
            error=f"Policy integrity verification failed: {error}",
        )

    try:
        parsed = AgentPolicy.from_backend_payload(
            response_data,
            default_timezone=default_timezone,
        )
    except ValueError as error:
        logger.error("Failed to parse backend policy: %s", error)
        return PolicySyncResult(success=False, error=f"Invalid policy schema: {error}")

    integrity = {
        "policy_version": policy_version,
        "checksum": checksum,
        "signature": signature,
        "signature_algorithm": signature_algorithm,
        "key_id": key_id,
        "signature_verified": signature_verified,
    }
    return PolicySyncResult(
        success=True,
        policy=parsed,
        policy_version=policy_version or parsed.version,
        integrity=integrity,
        signature_verified=signature_verified,
    )


async def fetch_active_policy(
    http_client: HTTPClient,
    config: AgentConfig,
    device_token: str,
    *,
    default_timezone: Optional[str] = None,
) -> PolicySyncResult:
    """Download active policy from GET /api/agent/policy and verify its integrity."""
    if not device_token:
        return PolicySyncResult(success=False, error="Missing device token")

    try:
        async with http_client as client:
            response = await client.get(
                "/api/agent/policy",
                device_token=device_token,
            )
    except AgentConnectionError as error:
        logger.warning("Policy sync connection failed: %s", error)
        return PolicySyncResult(success=False, error=str(error), status_code=503)
    except AgentTimeoutError as error:
        logger.warning("Policy sync timed out: %s", error)
        return PolicySyncResult(success=False, error=str(error), status_code=504)
    except AgentAPIError as error:
        logger.warning("Policy sync API error (%s): %s", error.status_code, error)
        return PolicySyncResult(
            success=False,
            error=str(error),
            status_code=error.status_code,
        )
    except AgentHTTPError as error:
        logger.warning("Policy sync HTTP error: %s", error)
        return PolicySyncResult(success=False, error=str(error))

    return verify_and_parse_agent_policy(
        response,
        config,
        default_timezone=default_timezone,
    )
