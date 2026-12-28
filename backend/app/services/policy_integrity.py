"""Policy integrity service for HMAC-SHA256 and Ed25519 signing."""

import base64
import hashlib
import hmac
import json
from typing import Any, Dict, Literal, Optional

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric import ed25519
from cryptography.hazmat.primitives import serialization

from backend.app.core.config import (
    POLICY_SIGNING_SECRET,
    POLICY_ED25519_PRIVATE_KEY_B64,
    POLICY_ED25519_PUBLIC_KEY_B64,
    POLICY_SIGNING_KEY_ID,
    IS_PRODUCTION,
)
from backend.app.models import Policy


class PolicySigningError(Exception):
    """Raised when policy signing/verification fails."""
    pass


def _canonicalize_policy(policy: Policy) -> str:
    """
    Create a canonical JSON representation of the policy for signing.
    
    This ensures the same policy always produces the same payload before signing.
    Only includes the policy content fields, not metadata like IDs or timestamps.
    """
    content: Dict[str, Any] = {
        "child_id": policy.child_id,
        "name": policy.name,
        "version": policy.version,
        "weekday_limit_min": policy.weekday_limit_min,
        "weekend_limit_min": policy.weekend_limit_min,
        "group_limits": policy.group_limits_json,
        "schedule_matrix": policy.schedule_matrix_json,
        "app_rules": policy.app_rules_json,
        "blocked_web_categories": policy.blocked_web_categories_json,
        "blocked_domains": policy.blocked_domains_json or [],
        "allowed_domains": policy.allowed_domains_json or [],
        "safe_search_enabled": policy.safe_search_enabled,
    }
    # Sort keys for deterministic JSON, use compact separators
    return json.dumps(content, sort_keys=True, separators=(",", ":"))


def _get_ed25519_private_key() -> ed25519.Ed25519PrivateKey:
    """Load Ed25519 private key from base64-encoded PEM."""
    if not POLICY_ED25519_PRIVATE_KEY_B64:
        raise PolicySigningError("Ed25519 private key not configured")
    try:
        pem_data = base64.b64decode(POLICY_ED25519_PRIVATE_KEY_B64)
        return serialization.load_pem_private_key(pem_data, password=None)
    except Exception as e:
        raise PolicySigningError(f"Failed to load Ed25519 private key: {e}")


def _get_ed25519_public_key() -> ed25519.Ed25519PublicKey:
    """Load Ed25519 public key from base64-encoded PEM."""
    if not POLICY_ED25519_PUBLIC_KEY_B64:
        raise PolicySigningError("Ed25519 public key not configured")
    try:
        pem_data = base64.b64decode(POLICY_ED25519_PUBLIC_KEY_B64)
        return serialization.load_pem_public_key(pem_data)
    except Exception as e:
        raise PolicySigningError(f"Failed to load Ed25519 public key: {e}")


def sign_policy_hmac(policy: Policy) -> str:
    """
    Create HMAC-SHA256 signature of a policy (development only).
    
    WARNING: This function must not be used in production.
    Production must use Ed25519 asymmetric signing.
    
    Returns:
        Hex-encoded HMAC-SHA256 signature
    """
    if IS_PRODUCTION:
        raise PolicySigningError("HMAC signing is not allowed in production. Use Ed25519.")
    canonical = _canonicalize_policy(policy)
    signature = hmac.new(
        POLICY_SIGNING_SECRET.encode(),
        canonical.encode(),
        hashlib.sha256
    ).hexdigest()
    return signature


def sign_policy_ed25519(policy: Policy) -> str:
    """
    Create Ed25519 signature of a policy.
    
    Returns:
        Base64-encoded Ed25519 signature
    """
    canonical = _canonicalize_policy(policy)
    private_key = _get_ed25519_private_key()
    signature = private_key.sign(canonical.encode())
    return base64.b64encode(signature).decode()


def verify_policy_signature_hmac(policy: Policy, signature: str) -> bool:
    """
    Verify a policy's HMAC-SHA256 signature (development only).
    
    Uses constant-time comparison to prevent timing attacks.
    """
    if IS_PRODUCTION:
        raise PolicySigningError("HMAC verification is not allowed in production. Use Ed25519.")
    expected_signature = sign_policy_hmac(policy)
    return hmac.compare_digest(expected_signature, signature)


def verify_policy_signature_ed25519(policy: Policy, signature: str) -> bool:
    """
    Verify a policy's Ed25519 signature.
    
    Returns:
        True if signature is valid, False otherwise
    """
    try:
        canonical = _canonicalize_policy(policy)
        public_key = _get_ed25519_public_key()
        signature_bytes = base64.b64decode(signature)
        public_key.verify(signature_bytes, canonical.encode())
        return True
    except (InvalidSignature, Exception):
        return False


def sign_policy(policy: Policy, algorithm: Literal["hmac", "ed25519"] = "hmac") -> str:
    """
    Create a signature of a policy using the specified algorithm.
    
    Args:
        policy: The policy to sign
        algorithm: "hmac" for HMAC-SHA256 (dev only), "ed25519" for Ed25519
    
    Returns:
        Signature string (hex for HMAC, base64 for Ed25519)
    
    Raises:
        PolicySigningError: If HMAC is requested in production
    """
    if algorithm == "hmac":
        return sign_policy_hmac(policy)
    elif algorithm == "ed25519":
        return sign_policy_ed25519(policy)
    else:
        raise ValueError(f"Unsupported algorithm: {algorithm}")


def verify_policy_signature(policy: Policy, signature: str, algorithm: Literal["hmac", "ed25519"] = "hmac") -> bool:
    """
    Verify a policy's signature using the specified algorithm.
    """
    if algorithm == "hmac":
        return verify_policy_signature_hmac(policy, signature)
    elif algorithm == "ed25519":
        return verify_policy_signature_ed25519(policy, signature)
    else:
        raise ValueError(f"Unsupported algorithm: {algorithm}")


def get_policy_integrity_info(policy: Policy, algorithm: Literal["hmac", "ed25519"] = "hmac") -> Dict[str, Any]:
    """
    Get integrity information for a policy including checksum and signature.
    
    Args:
        policy: The policy to get integrity info for
        algorithm: Signing algorithm to use ("hmac" or "ed25519")
    
    Returns:
        Dictionary with policy_id, version, checksum, signature, and algorithm info
    
    Raises:
        PolicySigningError: If HMAC is requested in production
    """
    if IS_PRODUCTION and algorithm == "hmac":
        raise PolicySigningError("HMAC is not allowed in production. Use Ed25519.")
    
    canonical = _canonicalize_policy(policy)
    checksum = hashlib.sha256(canonical.encode()).hexdigest()
    
    if algorithm == "hmac":
        signature = sign_policy_hmac(policy)
        sig_algorithm = "HMAC-SHA256"
    elif algorithm == "ed25519":
        signature = sign_policy_ed25519(policy)
        sig_algorithm = "Ed25519"
    else:
        raise ValueError(f"Unsupported algorithm: {algorithm}")
    
    return {
        "policy_id": policy.id,
        "version": policy.version,
        "checksum": checksum,
        "signature": signature,
        "algorithm": "SHA-256",
        "signature_algorithm": sig_algorithm,
        "key_id": POLICY_SIGNING_KEY_ID if algorithm == "ed25519" else None,
    }


def get_agent_policy_response(policy: Policy) -> Dict[str, Any]:
    """
    Get the complete policy response for Agent download.
    
    Production: Always uses Ed25519 (enforced by startup validation).
    Development: Uses Ed25519 if keys are configured, falls back to HMAC otherwise.
    
    The response includes everything the Agent needs to verify the policy.
    """
    # Determine which algorithm to use
    # In production, startup validation guarantees Ed25519 keys are configured
    use_ed25519 = bool(POLICY_ED25519_PRIVATE_KEY_B64 and POLICY_ED25519_PUBLIC_KEY_B64)
    algorithm = "ed25519" if use_ed25519 else "hmac"
    
    integrity = get_policy_integrity_info(policy, algorithm)
    
    # Build the full policy content for the Agent
    policy_content = {
        "id": policy.id,
        "child_id": policy.child_id,
        "name": policy.name,
        "version": policy.version,
        "is_active": policy.is_active,
        "weekday_limit_min": policy.weekday_limit_min,
        "weekend_limit_min": policy.weekend_limit_min,
        "group_limits": policy.group_limits_json,
        "schedule_matrix": policy.schedule_matrix_json,
        "app_rules": policy.app_rules_json,
        "blocked_web_categories": policy.blocked_web_categories_json,
        "blocked_domains": policy.blocked_domains_json or [],
        "allowed_domains": policy.allowed_domains_json or [],
        "safe_search_enabled": policy.safe_search_enabled,
        "created_by_parent_id": policy.created_by_parent_id,
        "created_at": policy.created_at.isoformat() if policy.created_at else None,
    }
    
    return {
        "policy": policy_content,
        "policy_version": policy.version,
        "checksum": integrity["checksum"],
        "signature": integrity["signature"],
        "signature_algorithm": integrity["signature_algorithm"],
        "key_id": integrity["key_id"],
    }
