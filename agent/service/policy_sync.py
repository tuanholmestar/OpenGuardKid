"""Policy synchronization service for GET /api/agent/policy with integrity verification."""

from dataclasses import dataclass, field
from typing import Any, Dict, Optional

from agent.config import ENV_DEVELOPMENT, ENV_PRODUCTION, AgentConfig
from agent.core.crypto import (
    CryptoError,
    PolicyVerifier,
    canonicalize_policy_for_verification,
    constant_time_compare,
    sha256_checksum,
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


def _policy_verification_mode(config: AgentConfig) -> str:
    """Return the only allowed verification mode, or raise CryptoError.

    Production never falls back to checksum-only. Checksum-only is available only
    when OGK_ENV=development AND OGK_ALLOW_CHECKSUM_ONLY_DEV=1. A key, when
    present, always takes the Ed25519 path; invalid PEM fails closed there.
    """
    env = (config.env or ENV_PRODUCTION).strip().lower()
    if env not in (ENV_PRODUCTION, ENV_DEVELOPMENT):
        raise CryptoError("Invalid OGK_ENV; refusing policy verification")

    if env == ENV_PRODUCTION and config.allow_checksum_only_dev:
        raise CryptoError("Checksum-only fallback is disabled in production")

    if config.ed25519_public_key_pem:
        return "ed25519"

    if env == ENV_DEVELOPMENT and config.allow_checksum_only_dev:
        return "checksum_only_dev"

    if env == ENV_PRODUCTION:
        raise CryptoError(
            "Production requires an Ed25519 public key; refusing checksum-only verification"
        )

    raise CryptoError(
        "Development requires an Ed25519 public key or explicit "
        "OGK_ALLOW_CHECKSUM_ONLY_DEV=1"
    )


@dataclass
class PolicySyncResult:
    """Result of fetching and validating active policy from Backend."""

    success: bool
    policy: Optional[AgentPolicy] = None
    policy_version: int = 0
    integrity: Dict[str, Any] = field(default_factory=dict)
    signature_verified: bool = False
    raw_policy: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    status_code: Optional[int] = None


def verify_and_parse_agent_policy(
    response_data: Dict[str, Any],
    config: AgentConfig,
    *,
    default_timezone: Optional[str] = None,
    current_policy_version: Optional[int] = None,
    current_policy_checksum: Optional[str] = None,
    expected_child_id: Optional[str] = None,
) -> PolicySyncResult:
    """Verify checksum/signature, anti-replay/equivocation, and child binding of /api/agent/policy."""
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
    envelope_version_raw = response_data.get("policy_version")
    body_version_raw = policy_data.get("version")
    policy_version = int(
        envelope_version_raw
        if envelope_version_raw is not None
        else (body_version_raw if body_version_raw is not None else 0)
    )

    signature_verified = False

    try:
        mode = _policy_verification_mode(config)
        if mode == "ed25519":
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
        else:
            # Explicit development-only checksum-only fallback. Never production.
            if not checksum:
                raise CryptoError("Missing checksum for development checksum-only policy")
            canonical = canonicalize_policy_for_verification(policy_data)
            if not verify_checksum(canonical, checksum):
                raise CryptoError("Policy checksum verification failed")
            signature_verified = False
            logger.warning(
                "Policy accepted with SHA-256 checksum only in explicit development "
                "mode; this is not production-verified"
            )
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

    if envelope_version_raw is not None and body_version_raw is not None:
        if int(envelope_version_raw) != int(body_version_raw):
            msg = (
                f"Policy version mismatch: envelope reports v{int(envelope_version_raw)} "
                f"but signed policy body has v{int(body_version_raw)}"
            )
            logger.error(msg)
            return PolicySyncResult(success=False, error=msg)

    effective_version = parsed.version if body_version_raw is not None else policy_version
    canonical_payload = canonicalize_policy_for_verification(policy_data)
    computed_checksum = sha256_checksum(canonical_payload)

    # Anti-replay protection: reject validly-signed older policy versions.
    if current_policy_version is not None and effective_version < int(current_policy_version):
        msg = (
            f"Policy replay rejected: incoming version {effective_version} is older than "
            f"current active version {int(current_policy_version)}"
        )
        logger.error(msg)
        return PolicySyncResult(success=False, error=msg)

    # Anti-equivocation protection: reject different policy content within the same version.
    if (
        current_policy_version is not None
        and effective_version == int(current_policy_version)
        and current_policy_checksum
    ):
        if not constant_time_compare(
            computed_checksum.strip().lower(),
            str(current_policy_checksum).strip().lower(),
        ):
            msg = (
                f"Policy equivocation rejected: incoming version {effective_version} matches "
                f"current active version {int(current_policy_version)} but checksum differs"
            )
            logger.error(msg)
            return PolicySyncResult(success=False, error=msg)

    # Cross-child policy binding: reject policy belonging to another child.
    resolved_expected_child = (expected_child_id or config.child_id or "").strip() or None
    incoming_child = (parsed.child_id or "").strip() or None
    if resolved_expected_child and incoming_child and incoming_child != resolved_expected_child:
        msg = (
            f"Cross-child policy rejected: policy child_id '{incoming_child}' does not match "
            f"paired child_id '{resolved_expected_child}'"
        )
        logger.error(msg)
        return PolicySyncResult(success=False, error=msg)

    integrity = {
        "policy_version": effective_version,
        "checksum": computed_checksum,
        "signature": signature,
        "signature_algorithm": signature_algorithm,
        "key_id": key_id,
        "signature_verified": signature_verified,
    }
    return PolicySyncResult(
        success=True,
        policy=parsed,
        policy_version=effective_version,
        integrity=integrity,
        signature_verified=signature_verified,
        raw_policy=dict(policy_data),
    )


async def fetch_active_policy(
    http_client: HTTPClient,
    config: AgentConfig,
    device_token: str,
    *,
    default_timezone: Optional[str] = None,
    current_policy_version: Optional[int] = None,
    current_policy_checksum: Optional[str] = None,
    expected_child_id: Optional[str] = None,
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
        current_policy_version=current_policy_version,
        current_policy_checksum=current_policy_checksum,
        expected_child_id=expected_child_id,
    )
