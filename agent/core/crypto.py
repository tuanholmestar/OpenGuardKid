"""Cryptography foundation for agent: SHA-256 checksum and Ed25519 verification."""

import base64
import hashlib
import hmac
import json
import secrets
from typing import Any, Dict, Optional

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519


class CryptoError(Exception):
    """Raised when cryptographic operation fails."""
    pass


def sha256_checksum(data: str) -> str:
    """Compute SHA-256 checksum of a string."""
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def sha256_checksum_bytes(data: bytes) -> str:
    """Compute SHA-256 checksum of bytes."""
    return hashlib.sha256(data).hexdigest()


def constant_time_compare(a: str, b: str) -> bool:
    """Constant-time string comparison to prevent timing attacks."""
    return secrets.compare_digest(a, b)


def verify_checksum(payload: str, expected_checksum: str) -> bool:
    """Verify that payload matches expected SHA-256 checksum."""
    actual = sha256_checksum(payload)
    return constant_time_compare(actual, expected_checksum)


def load_ed25519_public_key(pem_data: str) -> ed25519.Ed25519PublicKey:
    """Load Ed25519 public key from PEM string."""
    try:
        # Handle both base64-encoded and raw PEM
        if pem_data.startswith("-----BEGIN PUBLIC KEY-----"):
            pem_bytes = pem_data.encode("utf-8")
        else:
            # Assume base64 encoded
            pem_bytes = base64.b64decode(pem_data)

        public_key = serialization.load_pem_public_key(pem_bytes)
        if not isinstance(public_key, ed25519.Ed25519PublicKey):
            raise CryptoError("Public key is not Ed25519")
        return public_key
    except Exception as e:
        raise CryptoError(f"Failed to load Ed25519 public key: {e}") from e


def verify_ed25519_signature(
    public_key: ed25519.Ed25519PublicKey,
    signature_b64: str,
    payload: str,
) -> bool:
    """Verify Ed25519 signature of a payload."""
    try:
        signature_bytes = base64.b64decode(signature_b64)
        public_key.verify(signature_bytes, payload.encode("utf-8"))
        return True
    except InvalidSignature:
        return False
    except Exception as e:
        raise CryptoError(f"Signature verification failed: {e}") from e


def canonicalize_policy_for_verification(policy_data: Dict[str, Any]) -> str:
    """
    Create canonical JSON representation of policy for verification.
    Must match backend's _canonicalize_policy() exactly.

    The backend canonicalization ALWAYS includes blocked_domains and
    allowed_domains (defaulting to empty lists), so the agent must do the same
    to avoid a canonicalization mismatch that would reject valid policies.
    """
    content = {
        "child_id": policy_data.get("child_id"),
        "name": policy_data.get("name"),
        "version": policy_data.get("version"),
        "weekday_limit_min": policy_data.get("weekday_limit_min"),
        "weekend_limit_min": policy_data.get("weekend_limit_min"),
        "group_limits": policy_data.get("group_limits"),
        "schedule_matrix": policy_data.get("schedule_matrix"),
        "app_rules": policy_data.get("app_rules"),
        "blocked_web_categories": policy_data.get("blocked_web_categories"),
        "blocked_domains": policy_data.get("blocked_domains") or [],
        "allowed_domains": policy_data.get("allowed_domains") or [],
        "safe_search_enabled": policy_data.get("safe_search_enabled"),
    }

    # Sort keys for deterministic JSON, use compact separators
    return json.dumps(content, sort_keys=True, separators=(",", ":"))


class PolicyVerifier:
    """Verifies policy integrity: checksum and Ed25519 signature."""

    def __init__(self, public_key_pem: str, expected_key_id: Optional[str] = None):
        self.public_key = load_ed25519_public_key(public_key_pem)
        self.expected_key_id = expected_key_id

    def verify_policy(
        self,
        policy_data: Dict[str, Any],
        checksum: str,
        signature: str,
        signature_algorithm: str,
        key_id: Optional[str],
    ) -> bool:
        """
        Verify policy integrity.

        Args:
            policy_data: The policy content (from response.policy)
            checksum: SHA-256 checksum from response
            signature: Signature from response (base64 for Ed25519)
            signature_algorithm: "Ed25519" or "HMAC-SHA256"
            key_id: Key identifier from response

        Returns:
            True if all verifications pass

        Raises:
            CryptoError: If verification fails
        """
        # 1. Verify key_id matches expected (if configured)
        if self.expected_key_id and key_id != self.expected_key_id:
            raise CryptoError(f"Key ID mismatch: expected {self.expected_key_id}, got {key_id}")

        # 2. Verify checksum
        canonical = canonicalize_policy_for_verification(policy_data)
        if not verify_checksum(canonical, checksum):
            raise CryptoError("Policy checksum verification failed")

        # 3. Verify signature
        if signature_algorithm == "Ed25519":
            if not verify_ed25519_signature(self.public_key, signature, canonical):
                raise CryptoError("Ed25519 signature verification failed")
        elif signature_algorithm == "HMAC-SHA256":
            # HMAC verification requires the secret, which Agent doesn't have
            # In production, only Ed25519 should be used
            raise CryptoError("HMAC-SHA256 verification not supported in Agent (production requires Ed25519)")
        else:
            raise CryptoError(f"Unknown signature algorithm: {signature_algorithm}")

        return True