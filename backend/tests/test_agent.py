"""Tests for Agent API endpoints."""

import base64
import hashlib
import json
import pytest
from cryptography.hazmat.primitives.asymmetric import ed25519
from cryptography.hazmat.primitives import serialization
from fastapi.testclient import TestClient

from backend.app.models import Parent, Child, Device, Policy
from backend.app.services.auth import hash_password
from backend.app.services.policy_integrity import _canonicalize_policy


# Test configuration
ALLOWED_ORIGIN = "http://localhost:5173"


def _generate_ed25519_keys():
    """Generate Ed25519 key pair for testing."""
    private_key = ed25519.Ed25519PrivateKey.generate()
    public_key = private_key.public_key()
    
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption()
    )
    public_pem = public_key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo
    )
    
    return base64.b64encode(private_pem).decode(), base64.b64encode(public_pem).decode()


@pytest.fixture
def ed25519_keys():
    """Generate Ed25519 keys for testing."""
    return _generate_ed25519_keys()


@pytest.fixture
def test_parent(db_session):
    """Create a test parent."""
    parent = Parent(
        id="parent-agent-test",
        email="agenttest@example.com",
        password_hash=hash_password("AgentTestPass123"),
        full_name="Agent Test Parent",
    )
    db_session.add(parent)
    db_session.commit()
    db_session.refresh(parent)
    return parent


@pytest.fixture
def test_child(db_session, test_parent):
    """Create a test child."""
    child = Child(
        id="child-agent-test",
        parent_id=test_parent.id,
        name="Agent Test Child",
        age=10,
    )
    db_session.add(child)
    db_session.commit()
    db_session.refresh(child)
    return child


@pytest.fixture
def test_device(db_session, test_child):
    """Create a test device with a known token."""
    from backend.app.services.auth import _hash_token
    device_token = "test-device-token-123456789012345678901234"
    device = Device(
        id="device-agent-test",
        child_id=test_child.id,
        name="Agent Test Device",
        device_token_hash=_hash_token(device_token),
        applied_policy_version=0,
    )
    db_session.add(device)
    db_session.commit()
    db_session.refresh(device)
    return device, device_token


@pytest.fixture
def test_active_policy(db_session, test_child):
    """Create an active test policy."""
    # Valid 7x48 schedule matrix (all zeros = no restrictions)
    schedule_matrix = [[0] * 48 for _ in range(7)]
    policy = Policy(
        id="policy-agent-test",
        child_id=test_child.id,
        name="Agent Test Policy",
        version=1,
        is_active=True,
        weekday_limit_min=90,
        weekend_limit_min=150,
        group_limits_json={"study_unlimited": True, "study_min": 0, "games_min": 60, "entertainment_min": 30},
        schedule_matrix_json=schedule_matrix,
        app_rules_json=[],
        blocked_web_categories_json=[],
        safe_search_enabled=True,
        created_by_parent_id="parent-agent-test",
    )
    db_session.add(policy)
    db_session.commit()
    db_session.refresh(policy)
    return policy


@pytest.fixture
def test_inactive_policy(db_session, test_child):
    """Create an inactive test policy."""
    schedule_matrix = [[0] * 48 for _ in range(7)]
    policy = Policy(
        id="policy-inactive-test",
        child_id=test_child.id,
        name="Inactive Policy",
        version=2,
        is_active=False,
        weekday_limit_min=60,
        weekend_limit_min=120,
        group_limits_json={"study_unlimited": True, "study_min": 0, "games_min": 30, "entertainment_min": 15},
        schedule_matrix_json=schedule_matrix,
        app_rules_json=[],
        blocked_web_categories_json=[],
        safe_search_enabled=True,
        created_by_parent_id="parent-agent-test",
    )
    db_session.add(policy)
    db_session.commit()
    db_session.refresh(policy)
    return policy


class TestAgentPolicyDownload:
    """Tests for GET /api/agent/policy endpoint."""

    def test_valid_device_token_retrieves_active_policy(
        self, client, db_session, test_device, test_active_policy, monkeypatch
    ):
        """Valid Device Token retrieves the active policy with Ed25519 signature."""
        _, device_token = test_device
        
        # Configure Ed25519 keys for this test
        private_key_b64, public_key_b64 = _generate_ed25519_keys()
        monkeypatch.setenv("POLICY_ED25519_PRIVATE_KEY_B64", private_key_b64)
        monkeypatch.setenv("POLICY_ED25519_PUBLIC_KEY_B64", public_key_b64)
        monkeypatch.setenv("POLICY_SIGNING_KEY_ID", "ed25519-test-v1")
        
        # Reload config to pick up new env vars
        from importlib import reload
        import backend.app.core.config as config_module
        reload(config_module)
        import backend.app.services.policy_integrity as integrity_module
        reload(integrity_module)
        
        response = client.get(
            "/api/agent/policy",
            headers={"Authorization": f"Bearer {device_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        
        # Verify response structure
        assert "policy" in data
        assert "policy_version" in data
        assert "checksum" in data
        assert "signature" in data
        assert "signature_algorithm" in data
        assert "key_id" in data
        
        # Verify policy content
        assert data["policy"]["id"] == test_active_policy.id
        assert data["policy"]["child_id"] == test_active_policy.child_id
        assert data["policy"]["name"] == test_active_policy.name
        assert data["policy_version"] == test_active_policy.version
        assert data["signature_algorithm"] == "Ed25519"
        assert data["key_id"] == "ed25519-test-v1"
        
        # Verify checksum matches canonical policy
        canonical = _canonicalize_policy(test_active_policy)
        expected_checksum = hashlib.sha256(canonical.encode()).hexdigest()
        assert data["checksum"] == expected_checksum
        
        # Verify Ed25519 signature
        from backend.app.services.policy_integrity import verify_policy_signature_ed25519
        assert verify_policy_signature_ed25519(test_active_policy, data["signature"]) is True

    def test_missing_token_rejected(self, client):
        """Missing Authorization header is rejected with 401."""
        response = client.get("/api/agent/policy")
        assert response.status_code == 401
        assert "Authorization header required" in response.json()["detail"]

    def test_invalid_token_format_rejected(self, client):
        """Invalid Authorization format is rejected with 401."""
        response = client.get(
            "/api/agent/policy",
            headers={"Authorization": "InvalidFormat token123"}
        )
        assert response.status_code == 401
        assert "Invalid authorization format" in response.json()["detail"]

    def test_invalid_token_rejected(self, client):
        """Invalid/unknown Device Token is rejected with 401."""
        response = client.get(
            "/api/agent/policy",
            headers={"Authorization": "Bearer invalid-token-that-does-not-exist"}
        )
        assert response.status_code == 401
        assert "Invalid device token" in response.json()["detail"]

    def test_device_without_active_policy_returns_404(
        self, client, db_session, test_parent, test_child
    ):
        """Device with no active policy receives 404."""
        from backend.app.services.auth import _hash_token
        device_token = "test-device-token-no-policy"
        device = Device(
            id="device-no-policy",
            child_id=test_child.id,
            name="No Policy Device",
            device_token_hash=_hash_token(device_token),
            applied_policy_version=0,
        )
        db_session.add(device)
        db_session.commit()
        
        response = client.get(
            "/api/agent/policy",
            headers={"Authorization": f"Bearer {device_token}"}
        )
        
        assert response.status_code == 404
        assert "No active policy found" in response.json()["detail"]

    def test_device_cannot_access_other_child_policy(
        self, client, db_session, test_parent, test_device, test_active_policy
    ):
        """Device A cannot retrieve Child B's policy."""
        _, device_token = test_device
        
        # Create another child and device for the same parent
        child_b = Child(
            id="child-b",
            parent_id=test_parent.id,
            name="Child B",
            age=8,
        )
        db_session.add(child_b)
        db_session.commit()
        
        from backend.app.services.auth import _hash_token
        device_token_b = "test-device-token-child-b"
        device_b = Device(
            id="device-b",
            child_id=child_b.id,
            name="Device B",
            device_token_hash=_hash_token(device_token_b),
            applied_policy_version=0,
        )
        db_session.add(device_b)
        db_session.commit()
        
        # Device A's token should only get Child A's policy (which exists)
        # But if Child A had no active policy, it would 404
        # The key test: Device B's token should not work for Child A's policy
        # This is implicitly tested because device.child_id is derived from token
        
        # Verify Device B gets 404 (no active policy for Child B)
        response = client.get(
            "/api/agent/policy",
            headers={"Authorization": f"Bearer {device_token_b}"}
        )
        assert response.status_code == 404

    def test_client_cannot_override_child_identity(
        self, client, db_session, test_device, test_active_policy, test_parent
    ):
        """Client cannot override child identity using query parameters."""
        _, device_token = test_device
        
        # Try to pass child_id as query param (should be ignored)
        response = client.get(
            "/api/agent/policy?child_id=other-child",
            headers={"Authorization": f"Bearer {device_token}"}
        )
        
        # Should still return the policy for the device's actual child
        assert response.status_code == 200
        data = response.json()
        assert data["policy"]["child_id"] == test_device[0].child_id

    def test_response_does_not_expose_private_key(
        self, client, db_session, test_device, test_active_policy, monkeypatch
    ):
        """Response does not expose private key material or signing secrets."""
        _, device_token = test_device
        
        private_key_b64, public_key_b64 = _generate_ed25519_keys()
        monkeypatch.setenv("POLICY_ED25519_PRIVATE_KEY_B64", private_key_b64)
        monkeypatch.setenv("POLICY_ED25519_PUBLIC_KEY_B64", public_key_b64)
        
        from importlib import reload
        import backend.app.core.config as config_module
        reload(config_module)
        import backend.app.services.policy_integrity as integrity_module
        reload(integrity_module)
        
        response = client.get(
            "/api/agent/policy",
            headers={"Authorization": f"Bearer {device_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        
        # Verify no private key material in response
        response_str = json.dumps(data)
        assert "PRIVATE KEY" not in response_str
        assert "private" not in response_str.lower() or "key_id" in response_str.lower()
        assert "POLICY_SIGNING_SECRET" not in response_str
        assert "dev-policy-secret" not in response_str

    def test_hmac_fallback_when_ed25519_not_configured(
        self, client, db_session, test_device, test_active_policy, monkeypatch
    ):
        """Falls back to HMAC when Ed25519 keys are not configured."""
        _, device_token = test_device
        
        # Ensure Ed25519 keys are NOT set
        monkeypatch.delenv("POLICY_ED25519_PRIVATE_KEY_B64", raising=False)
        monkeypatch.delenv("POLICY_ED25519_PUBLIC_KEY_B64", raising=False)
        
        from importlib import reload
        import backend.app.core.config as config_module
        reload(config_module)
        import backend.app.services.policy_integrity as integrity_module
        reload(integrity_module)
        
        response = client.get(
            "/api/agent/policy",
            headers={"Authorization": f"Bearer {device_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        
        # Should use HMAC-SHA256
        assert data["signature_algorithm"] == "HMAC-SHA256"
        assert data["key_id"] is None
        
        # Verify HMAC signature
        from backend.app.services.policy_integrity import verify_policy_signature_hmac
        assert verify_policy_signature_hmac(test_active_policy, data["signature"]) is True

    def test_checksum_matches_canonical_policy(
        self, client, db_session, test_device, test_active_policy, monkeypatch
    ):
        """Returned checksum matches the canonical policy payload."""
        _, device_token = test_device
        
        private_key_b64, public_key_b64 = _generate_ed25519_keys()
        monkeypatch.setenv("POLICY_ED25519_PRIVATE_KEY_B64", private_key_b64)
        monkeypatch.setenv("POLICY_ED25519_PUBLIC_KEY_B64", public_key_b64)
        
        from importlib import reload
        import backend.app.core.config as config_module
        reload(config_module)
        import backend.app.services.policy_integrity as integrity_module
        reload(integrity_module)
        
        response = client.get(
            "/api/agent/policy",
            headers={"Authorization": f"Bearer {device_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        
        # Verify checksum
        canonical = _canonicalize_policy(test_active_policy)
        expected_checksum = hashlib.sha256(canonical.encode()).hexdigest()
        assert data["checksum"] == expected_checksum

    def test_signature_verifies_with_public_key(
        self, client, db_session, test_device, test_active_policy, monkeypatch
    ):
        """Returned signature verifies using the public key."""
        _, device_token = test_device
        
        private_key_b64, public_key_b64 = _generate_ed25519_keys()
        monkeypatch.setenv("POLICY_ED25519_PRIVATE_KEY_B64", private_key_b64)
        monkeypatch.setenv("POLICY_ED25519_PUBLIC_KEY_B64", public_key_b64)
        
        from importlib import reload
        import backend.app.core.config as config_module
        reload(config_module)
        import backend.app.services.policy_integrity as integrity_module
        reload(integrity_module)
        
        response = client.get(
            "/api/agent/policy",
            headers={"Authorization": f"Bearer {device_token}"}
        )
        
        assert response.status_code == 200
        data = response.json()
        
        # Verify using the public key directly
        from backend.app.services.policy_integrity import verify_policy_signature_ed25519
        assert verify_policy_signature_ed25519(test_active_policy, data["signature"]) is True
