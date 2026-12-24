"""Tests for agent cryptography."""

import base64
import hashlib
from unittest.mock import patch

import pytest
from cryptography.hazmat.primitives.asymmetric import ed25519
from cryptography.hazmat.primitives import serialization

from agent.core.crypto import (
    sha256_checksum,
    sha256_checksum_bytes,
    constant_time_compare,
    verify_checksum,
    load_ed25519_public_key,
    verify_ed25519_signature,
    canonicalize_policy_for_verification,
    PolicyVerifier,
    CryptoError,
)


class TestSHA256:
    """Tests for SHA-256 functions."""

    def test_sha256_checksum(self):
        """Test SHA-256 checksum computation."""
        data = "test data"
        expected = hashlib.sha256(data.encode("utf-8")).hexdigest()
        assert sha256_checksum(data) == expected

    def test_sha256_checksum_bytes(self):
        """Test SHA-256 checksum of bytes."""
        data = b"test bytes"
        expected = hashlib.sha256(data).hexdigest()
        assert sha256_checksum_bytes(data) == expected

    def test_constant_time_compare_equal(self):
        """Test constant-time compare with equal strings."""
        assert constant_time_compare("abc", "abc") is True

    def test_constant_time_compare_not_equal(self):
        """Test constant-time compare with different strings."""
        assert constant_time_compare("abc", "def") is False

    def test_verify_checksum_match(self):
        """Test checksum verification with matching checksum."""
        data = "test data"
        checksum = sha256_checksum(data)
        assert verify_checksum(data, checksum) is True

    def test_verify_checksum_mismatch(self):
        """Test checksum verification with mismatched checksum."""
        assert verify_checksum("data", "wrong_checksum") is False


class TestEd25519:
    """Tests for Ed25519 functions."""

    @pytest.fixture
    def key_pair(self):
        """Generate Ed25519 key pair for testing."""
        private_key = ed25519.Ed25519PrivateKey.generate()
        public_key = private_key.public_key()
        return private_key, public_key

    @pytest.fixture
    def public_key_pem(self, key_pair):
        """Get public key as PEM string."""
        _, public_key = key_pair
        pem = public_key.public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        return pem.decode("utf-8")

    @pytest.fixture
    def public_key_pem_b64(self, public_key_pem):
        """Get public key as base64-encoded PEM."""
        return base64.b64encode(public_key_pem.encode("utf-8")).decode("utf-8")

    def test_load_ed25519_public_key_from_pem(self, public_key_pem):
        """Test loading public key from PEM string."""
        key = load_ed25519_public_key(public_key_pem)
        assert isinstance(key, ed25519.Ed25519PublicKey)

    def test_load_ed25519_public_key_from_b64(self, public_key_pem_b64):
        """Test loading public key from base64-encoded PEM."""
        key = load_ed25519_public_key(public_key_pem_b64)
        assert isinstance(key, ed25519.Ed25519PublicKey)

    def test_load_ed25519_public_key_invalid(self):
        """Test loading invalid public key raises error."""
        with pytest.raises(CryptoError):
            load_ed25519_public_key("invalid")

    def test_verify_ed25519_signature_valid(self, key_pair):
        """Test verifying valid Ed25519 signature."""
        private_key, public_key = key_pair
        payload = "test payload"
        signature = private_key.sign(payload.encode("utf-8"))
        signature_b64 = base64.b64encode(signature).decode("utf-8")

        assert verify_ed25519_signature(public_key, signature_b64, payload) is True

    def test_verify_ed25519_signature_invalid(self, key_pair):
        """Test verifying invalid Ed25519 signature."""
        _, public_key = key_pair
        payload = "test payload"
        wrong_signature = base64.b64encode(b"wrong").decode("utf-8")

        assert verify_ed25519_signature(public_key, wrong_signature, payload) is False

    def test_verify_ed25519_signature_wrong_payload(self, key_pair):
        """Test verifying signature with wrong payload."""
        private_key, public_key = key_pair
        payload = "test payload"
        signature = private_key.sign(payload.encode("utf-8"))
        signature_b64 = base64.b64encode(signature).decode("utf-8")

        assert verify_ed25519_signature(public_key, signature_b64, "wrong payload") is False


class TestCanonicalizePolicy:
    """Tests for policy canonicalization."""

    def test_canonicalize_policy_basic(self):
        """Test canonicalizing a basic policy."""
        policy = {
            "child_id": "child-123",
            "name": "Test Policy",
            "version": 1,
            "weekday_limit_min": 90,
            "weekend_limit_min": 150,
            "group_limits": {"study_unlimited": True, "study_min": 0, "games_min": 60, "entertainment_min": 30},
            "schedule_matrix": [[0] * 48 for _ in range(7)],
            "app_rules": [],
            "blocked_web_categories": [],
            "safe_search_enabled": True,
        }

        canonical = canonicalize_policy_for_verification(policy)
        # Should be valid JSON with sorted keys
        import json
        parsed = json.loads(canonical)
        assert parsed["child_id"] == "child-123"
        assert parsed["version"] == 1

    def test_canonicalize_policy_excludes_extra_fields(self):
        """Test that extra fields not in canonical list are excluded."""
        policy = {
            "child_id": "child-123",
            "name": "Test Policy",
            "version": 1,
            "weekday_limit_min": 90,
            "weekend_limit_min": 150,
            "group_limits": {},
            "schedule_matrix": [],
            "app_rules": [],
            "blocked_web_categories": [],
            "safe_search_enabled": True,
            "extra_field": "should_be_excluded",
            "id": "policy-123",
            "created_at": "2024-01-01T00:00:00Z",
        }

        canonical = canonicalize_policy_for_verification(policy)
        import json
        parsed = json.loads(canonical)
        assert "extra_field" not in parsed
        assert "id" not in parsed
        assert "created_at" not in parsed

    def test_canonicalize_policy_deterministic(self):
        """Test that canonicalization is deterministic (same input -> same output)."""
        policy = {
            "child_id": "child-123",
            "name": "Test Policy",
            "version": 1,
            "weekday_limit_min": 90,
            "weekend_limit_min": 150,
            "group_limits": {"games_min": 60, "study_min": 0},  # Different key order
            "schedule_matrix": [],
            "app_rules": [],
            "blocked_web_categories": [],
            "safe_search_enabled": True,
        }

        canonical1 = canonicalize_policy_for_verification(policy)
        canonical2 = canonicalize_policy_for_verification(policy)
        assert canonical1 == canonical2


class TestPolicyVerifier:
    """Tests for PolicyVerifier."""

    @pytest.fixture
    def key_pair(self):
        """Generate Ed25519 key pair for testing."""
        private_key = ed25519.Ed25519PrivateKey.generate()
        public_key = private_key.public_key()
        return private_key, public_key

    @pytest.fixture
    def public_key_pem(self, key_pair):
        """Get public key as PEM string."""
        _, public_key = key_pair
        pem = public_key.public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        return pem.decode("utf-8")

    @pytest.fixture
    def policy_data(self):
        """Sample policy data."""
        return {
            "child_id": "child-123",
            "name": "Test Policy",
            "version": 1,
            "weekday_limit_min": 90,
            "weekend_limit_min": 150,
            "group_limits": {"study_unlimited": True, "study_min": 0, "games_min": 60, "entertainment_min": 30},
            "schedule_matrix": [[0] * 48 for _ in range(7)],
            "app_rules": [],
            "blocked_web_categories": [],
            "safe_search_enabled": True,
        }

    def test_verify_policy_success(self, public_key_pem, policy_data, key_pair):
        """Test successful policy verification."""
        private_key, _ = key_pair
        canonical = canonicalize_policy_for_verification(policy_data)
        checksum = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        signature = private_key.sign(canonical.encode("utf-8"))
        signature_b64 = base64.b64encode(signature).decode("utf-8")

        verifier = PolicyVerifier(public_key_pem, expected_key_id="key-v1")
        result = verifier.verify_policy(
            policy_data=policy_data,
            checksum=checksum,
            signature=signature_b64,
            signature_algorithm="Ed25519",
            key_id="key-v1",
        )
        assert result is True

    def test_verify_policy_checksum_mismatch(self, public_key_pem, policy_data, key_pair):
        """Test policy verification fails with checksum mismatch."""
        private_key, _ = key_pair
        canonical = canonicalize_policy_for_verification(policy_data)
        wrong_checksum = "0" * 64
        signature = private_key.sign(canonical.encode("utf-8"))
        signature_b64 = base64.b64encode(signature).decode("utf-8")

        verifier = PolicyVerifier(public_key_pem)
        with pytest.raises(CryptoError, match="checksum verification failed"):
            verifier.verify_policy(
                policy_data=policy_data,
                checksum=wrong_checksum,
                signature=signature_b64,
                signature_algorithm="Ed25519",
                key_id="key-v1",
            )

    def test_verify_policy_signature_mismatch(self, public_key_pem, policy_data):
        """Test policy verification fails with signature mismatch."""
        canonical = canonicalize_policy_for_verification(policy_data)
        checksum = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        wrong_signature = base64.b64encode(b"wrong").decode("utf-8")

        verifier = PolicyVerifier(public_key_pem)
        with pytest.raises(CryptoError, match="signature verification failed"):
            verifier.verify_policy(
                policy_data=policy_data,
                checksum=checksum,
                signature=wrong_signature,
                signature_algorithm="Ed25519",
                key_id="key-v1",
            )

    def test_verify_policy_key_id_mismatch(self, public_key_pem, policy_data, key_pair):
        """Test policy verification fails with key ID mismatch."""
        private_key, _ = key_pair
        canonical = canonicalize_policy_for_verification(policy_data)
        checksum = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        signature = private_key.sign(canonical.encode("utf-8"))
        signature_b64 = base64.b64encode(signature).decode("utf-8")

        verifier = PolicyVerifier(public_key_pem, expected_key_id="key-v1")
        with pytest.raises(CryptoError, match="Key ID mismatch"):
            verifier.verify_policy(
                policy_data=policy_data,
                checksum=checksum,
                signature=signature_b64,
                signature_algorithm="Ed25519",
                key_id="key-v2",
            )

    def test_verify_policy_hmac_not_supported(self, public_key_pem, policy_data):
        """Test that HMAC-SHA256 verification is not supported."""
        canonical = canonicalize_policy_for_verification(policy_data)
        checksum = hashlib.sha256(canonical.encode("utf-8")).hexdigest()

        verifier = PolicyVerifier(public_key_pem)
        with pytest.raises(CryptoError, match="HMAC-SHA256 verification not supported"):
            verifier.verify_policy(
                policy_data=policy_data,
                checksum=checksum,
                signature="hmac-signature",
                signature_algorithm="HMAC-SHA256",
                key_id=None,
            )

    def test_verify_policy_unknown_algorithm(self, public_key_pem, policy_data):
        """Test that unknown algorithm raises error."""
        # Provide valid checksum so we reach algorithm check
        canonical = canonicalize_policy_for_verification(policy_data)
        checksum = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        
        verifier = PolicyVerifier(public_key_pem)
        with pytest.raises(CryptoError, match="Unknown signature algorithm"):
            verifier.verify_policy(
                policy_data=policy_data,
                checksum=checksum,
                signature="signature",
                signature_algorithm="Unknown",
                key_id="key-v1",
            )

    @pytest.mark.parametrize(
        "tampered_field,tampered_value",
        [
            ("child_id", "child-999"),
            ("version", 99),
        ],
    )
    def test_tampering_child_id_or_version_invalidates_ed25519_signature(
        self,
        public_key_pem,
        policy_data,
        key_pair,
        tampered_field,
        tampered_value,
    ):
        """Confirm child_id and version are bound inside the signed canonical payload:
        even if an attacker recomputes SHA-256 checksum for tampered child_id/version,
        Ed25519 signature verification must reject it.
        """
        private_key, public_key = key_pair
        original_canonical = canonicalize_policy_for_verification(policy_data)
        signature = private_key.sign(original_canonical.encode("utf-8"))
        signature_b64 = base64.b64encode(signature).decode("utf-8")

        tampered = dict(policy_data)
        tampered[tampered_field] = tampered_value
        tampered_canonical = canonicalize_policy_for_verification(tampered)
        assert tampered_canonical != original_canonical
        assert verify_ed25519_signature(public_key, signature_b64, tampered_canonical) is False

        recomputed_checksum = hashlib.sha256(tampered_canonical.encode("utf-8")).hexdigest()
        verifier = PolicyVerifier(public_key_pem, expected_key_id="key-v1")
        with pytest.raises(CryptoError, match="Ed25519 signature verification failed"):
            verifier.verify_policy(
                policy_data=tampered,
                checksum=recomputed_checksum,
                signature=signature_b64,
                signature_algorithm="Ed25519",
                key_id="key-v1",
            )
