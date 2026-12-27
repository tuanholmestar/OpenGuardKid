"""Tests for production Ed25519 key validation and configuration."""

import base64
import os
import pytest
from cryptography.hazmat.primitives.asymmetric import ed25519
from cryptography.hazmat.primitives import serialization
from fastapi.testclient import TestClient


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


def _generate_mismatched_keys():
    """Generate a different Ed25519 key pair for mismatch testing."""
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


@pytest.fixture(autouse=True)
def _valid_ip_hash_secret(monkeypatch):
    """Provide a valid IP_HASH_SECRET for production Ed25519 tests.

    Production startup validates IP_HASH_SECRET before the Ed25519 key checks, so
    without it every production test would fail for the wrong reason. Missing/
    invalid IP_HASH_SECRET coverage is tested separately in
    test_login_rate_limit.py and is intentionally left untouched here.
    """
    monkeypatch.setenv(
        "IP_HASH_SECRET",
        "test-ip-hash-secret-0123456789abcdef0123456789abcdef",
    )


@pytest.fixture(autouse=True)
def _restore_dev_config():
    """Restore development config after each test so later modules are unaffected."""
    yield
    import os
    from importlib import reload
    os.environ["ENVIRONMENT"] = "development"
    os.environ.pop("POLICY_ED25519_PRIVATE_KEY_B64", None)
    os.environ.pop("POLICY_ED25519_PUBLIC_KEY_B64", None)
    os.environ.pop("POLICY_SIGNING_KEY_ID", None)
    os.environ["POLICY_SIGNING_SECRET"] = "dev-policy-secret-change-in-production"
    os.environ["ALLOWED_ORIGINS"] = "http://localhost:5173,http://127.0.0.1:5173"
    import backend.app.core.config as config_module
    import backend.app.services.policy_integrity as integrity_module
    reload(config_module)
    reload(integrity_module)


class TestProductionEd25519Validation:
    """Tests for production Ed25519 startup validation."""

    def test_production_with_valid_keys_starts_successfully(self, monkeypatch):
        """Production with valid matching Ed25519 keys starts successfully."""
        private_key_b64, public_key_b64 = _generate_ed25519_keys()
        
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.setenv("POLICY_ED25519_PRIVATE_KEY_B64", private_key_b64)
        monkeypatch.setenv("POLICY_ED25519_PUBLIC_KEY_B64", public_key_b64)
        monkeypatch.setenv("POLICY_SIGNING_KEY_ID", "ed25519-test-v1")
        monkeypatch.setenv("POLICY_SIGNING_SECRET", "production-secret-different-from-dev")
        monkeypatch.setenv("ALLOWED_ORIGINS", "https://example.com")
        
        # Reload config module to trigger validation
        from importlib import reload
        import backend.app.core.config as config_module
        reload(config_module)
        
        # Should not raise
        assert config_module.IS_PRODUCTION is True
        assert config_module.POLICY_ED25519_PRIVATE_KEY_B64 == private_key_b64
        assert config_module.POLICY_ED25519_PUBLIC_KEY_B64 == public_key_b64

    def test_production_missing_private_key_fails(self, monkeypatch):
        """Production with missing private key fails at startup."""
        _, public_key_b64 = _generate_ed25519_keys()
        
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.setenv("POLICY_ED25519_PUBLIC_KEY_B64", public_key_b64)
        monkeypatch.setenv("POLICY_SIGNING_KEY_ID", "ed25519-test-v1")
        monkeypatch.setenv("POLICY_SIGNING_SECRET", "production-secret")
        monkeypatch.setenv("ALLOWED_ORIGINS", "https://example.com")
        monkeypatch.delenv("POLICY_ED25519_PRIVATE_KEY_B64", raising=False)
        
        from importlib import reload
        import backend.app.core.config as config_module
        
        with pytest.raises(RuntimeError, match="POLICY_ED25519_PRIVATE_KEY_B64 must be set in production"):
            reload(config_module)

    def test_production_missing_public_key_fails(self, monkeypatch):
        """Production with missing public key fails at startup."""
        private_key_b64, _ = _generate_ed25519_keys()
        
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.setenv("POLICY_ED25519_PRIVATE_KEY_B64", private_key_b64)
        monkeypatch.setenv("POLICY_SIGNING_KEY_ID", "ed25519-test-v1")
        monkeypatch.setenv("POLICY_SIGNING_SECRET", "production-secret")
        monkeypatch.setenv("ALLOWED_ORIGINS", "https://example.com")
        monkeypatch.delenv("POLICY_ED25519_PUBLIC_KEY_B64", raising=False)
        
        from importlib import reload
        import backend.app.core.config as config_module
        
        with pytest.raises(RuntimeError, match="POLICY_ED25519_PUBLIC_KEY_B64 must be set in production"):
            reload(config_module)

    def test_production_missing_key_id_fails(self, monkeypatch):
        """Production with missing key ID fails at startup."""
        private_key_b64, public_key_b64 = _generate_ed25519_keys()
        
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.setenv("POLICY_ED25519_PRIVATE_KEY_B64", private_key_b64)
        monkeypatch.setenv("POLICY_ED25519_PUBLIC_KEY_B64", public_key_b64)
        monkeypatch.setenv("POLICY_SIGNING_SECRET", "production-secret")
        monkeypatch.setenv("ALLOWED_ORIGINS", "https://example.com")
        monkeypatch.delenv("POLICY_SIGNING_KEY_ID", raising=False)
        
        from importlib import reload
        import backend.app.core.config as config_module
        
        with pytest.raises(RuntimeError, match="POLICY_SIGNING_KEY_ID must be explicitly set in production"):
            reload(config_module)

    def test_production_malformed_base64_fails(self, monkeypatch):
        """Production with malformed base64 fails at startup."""
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.setenv("POLICY_ED25519_PRIVATE_KEY_B64", "not-valid-base64!")
        monkeypatch.setenv("POLICY_ED25519_PUBLIC_KEY_B64", "also-invalid!!")
        monkeypatch.setenv("POLICY_SIGNING_KEY_ID", "ed25519-test-v1")
        monkeypatch.setenv("POLICY_SIGNING_SECRET", "production-secret")
        monkeypatch.setenv("ALLOWED_ORIGINS", "https://example.com")
        
        from importlib import reload
        import backend.app.core.config as config_module
        
        with pytest.raises(RuntimeError, match="Failed to decode base64 Ed25519 keys"):
            reload(config_module)

    def test_production_invalid_pem_fails(self, monkeypatch):
        """Production with invalid PEM format fails at startup."""
        # Valid base64 but not PEM
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.setenv("POLICY_ED25519_PRIVATE_KEY_B64", base64.b64encode(b"not a pem").decode())
        monkeypatch.setenv("POLICY_ED25519_PUBLIC_KEY_B64", base64.b64encode(b"also not pem").decode())
        monkeypatch.setenv("POLICY_SIGNING_KEY_ID", "ed25519-test-v1")
        monkeypatch.setenv("POLICY_SIGNING_SECRET", "production-secret")
        monkeypatch.setenv("ALLOWED_ORIGINS", "https://example.com")
        
        from importlib import reload
        import backend.app.core.config as config_module
        
        with pytest.raises(RuntimeError, match="Failed to parse Ed25519 private key"):
            reload(config_module)

    def test_production_mismatched_key_pair_fails(self, monkeypatch):
        """Production with mismatched private/public key pair fails at startup."""
        private_key_b64, _ = _generate_ed25519_keys()
        _, public_key_b64 = _generate_mismatched_keys()  # Different key pair
        
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.setenv("POLICY_ED25519_PRIVATE_KEY_B64", private_key_b64)
        monkeypatch.setenv("POLICY_ED25519_PUBLIC_KEY_B64", public_key_b64)
        monkeypatch.setenv("POLICY_SIGNING_KEY_ID", "ed25519-test-v1")
        monkeypatch.setenv("POLICY_SIGNING_SECRET", "production-secret")
        monkeypatch.setenv("ALLOWED_ORIGINS", "https://example.com")
        
        from importlib import reload
        import backend.app.core.config as config_module
        
        with pytest.raises(RuntimeError, match="Ed25519 private and public keys do not match"):
            reload(config_module)

    def test_production_with_dev_hmac_secret_fails(self, monkeypatch):
        """Production with development HMAC secret fails at startup."""
        private_key_b64, public_key_b64 = _generate_ed25519_keys()
        
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.setenv("POLICY_ED25519_PRIVATE_KEY_B64", private_key_b64)
        monkeypatch.setenv("POLICY_ED25519_PUBLIC_KEY_B64", public_key_b64)
        monkeypatch.setenv("POLICY_SIGNING_KEY_ID", "ed25519-test-v1")
        monkeypatch.setenv("POLICY_SIGNING_SECRET", "dev-policy-secret-change-in-production")  # Dev default
        monkeypatch.setenv("ALLOWED_ORIGINS", "https://example.com")
        
        from importlib import reload
        import backend.app.core.config as config_module
        
        with pytest.raises(RuntimeError, match="POLICY_SIGNING_SECRET must be changed from development default"):
            reload(config_module)

    def test_production_cannot_silently_fallback_to_hmac(self, monkeypatch):
        """Production cannot silently fall back to HMAC - must use Ed25519."""
        private_key_b64, public_key_b64 = _generate_ed25519_keys()
        
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.setenv("POLICY_ED25519_PRIVATE_KEY_B64", private_key_b64)
        monkeypatch.setenv("POLICY_ED25519_PUBLIC_KEY_B64", public_key_b64)
        monkeypatch.setenv("POLICY_SIGNING_KEY_ID", "ed25519-test-v1")
        monkeypatch.setenv("POLICY_SIGNING_SECRET", "production-secret")
        monkeypatch.setenv("ALLOWED_ORIGINS", "https://example.com")
        
        from importlib import reload
        import backend.app.core.config as config_module
        reload(config_module)
        
        # Verify that get_agent_policy_response would use Ed25519, not HMAC
        import backend.app.services.policy_integrity as integrity_module
        reload(integrity_module)
        
        # In production, HMAC functions should raise if called
        from backend.app.models import Policy
        policy = Policy(
            id="test-policy", child_id="test-child", name="Test", version=1,
            is_active=True, weekday_limit_min=90, weekend_limit_min=150
        )
        
        # These should raise in production
        with pytest.raises(Exception, match="not allowed in production"):
            integrity_module.sign_policy_hmac(policy)
        
        with pytest.raises(Exception, match="not allowed in production"):
            integrity_module.verify_policy_signature_hmac(policy, "dummy")

    def test_development_hmac_fallback_works(self, monkeypatch):
        """Development HMAC fallback continues to work when Ed25519 not configured."""
        monkeypatch.setenv("ENVIRONMENT", "development")
        monkeypatch.delenv("POLICY_ED25519_PRIVATE_KEY_B64", raising=False)
        monkeypatch.delenv("POLICY_ED25519_PUBLIC_KEY_B64", raising=False)
        monkeypatch.setenv("POLICY_SIGNING_SECRET", "dev-policy-secret-change-in-production")
        monkeypatch.setenv("ALLOWED_ORIGINS", "http://localhost:5173")
        
        from importlib import reload
        import backend.app.core.config as config_module
        reload(config_module)
        
        assert config_module.IS_PRODUCTION is False
        
        import backend.app.services.policy_integrity as integrity_module
        reload(integrity_module)
        
        from backend.app.models import Policy
        policy = Policy(
            id="test-policy", child_id="test-child", name="Test", version=1,
            is_active=True, weekday_limit_min=90, weekend_limit_min=150
        )
        
        # HMAC should work in development
        sig = integrity_module.sign_policy_hmac(policy)
        assert isinstance(sig, str)
        assert len(sig) == 64  # hex encoded SHA256
        
        # Verification should work
        assert integrity_module.verify_policy_signature_hmac(policy, sig) is True

    def test_development_ed25519_signing_and_verification_works(self, monkeypatch):
        """Development Ed25519 signing and verification continue to work when keys configured."""
        private_key_b64, public_key_b64 = _generate_ed25519_keys()
        
        monkeypatch.setenv("ENVIRONMENT", "development")
        monkeypatch.setenv("POLICY_ED25519_PRIVATE_KEY_B64", private_key_b64)
        monkeypatch.setenv("POLICY_ED25519_PUBLIC_KEY_B64", public_key_b64)
        monkeypatch.setenv("POLICY_SIGNING_KEY_ID", "ed25519-dev-v1")
        monkeypatch.setenv("POLICY_SIGNING_SECRET", "dev-secret")
        monkeypatch.setenv("ALLOWED_ORIGINS", "http://localhost:5173")
        
        from importlib import reload
        import backend.app.core.config as config_module
        reload(config_module)
        
        import backend.app.services.policy_integrity as integrity_module
        reload(integrity_module)
        
        from backend.app.models import Policy
        policy = Policy(
            id="test-policy", child_id="test-child", name="Test", version=1,
            is_active=True, weekday_limit_min=90, weekend_limit_min=150
        )
        
        # Ed25519 signing should work
        sig = integrity_module.sign_policy_ed25519(policy)
        assert isinstance(sig, str)
        
        # Verification should work
        assert integrity_module.verify_policy_signature_ed25519(policy, sig) is True
        
        # get_agent_policy_response should use Ed25519
        response = integrity_module.get_agent_policy_response(policy)
        assert response["signature_algorithm"] == "Ed25519"
        assert response["key_id"] == "ed25519-dev-v1"


class TestAgentAPIProductionBehavior:
    """Tests for Agent API behavior in production."""

    def test_agent_api_uses_ed25519_in_production(self, monkeypatch):
        """Agent API returns Ed25519 signature in production."""
        private_key_b64, public_key_b64 = _generate_ed25519_keys()
        
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.setenv("POLICY_ED25519_PRIVATE_KEY_B64", private_key_b64)
        monkeypatch.setenv("POLICY_ED25519_PUBLIC_KEY_B64", public_key_b64)
        monkeypatch.setenv("POLICY_SIGNING_KEY_ID", "ed25519-prod-v1")
        monkeypatch.setenv("POLICY_SIGNING_SECRET", "production-secret")
        monkeypatch.setenv("ALLOWED_ORIGINS", "https://example.com")
        
        from importlib import reload
        import backend.app.core.config as config_module
        reload(config_module)
        import backend.app.services.policy_integrity as integrity_module
        reload(integrity_module)
        import backend.app.main as main_module
        reload(main_module)
        
        from backend.app.models import Parent, Child, Device, Policy
        from backend.app.services.auth import hash_password, _hash_token
        from backend.app.core.database import Base, get_db
        from sqlalchemy import create_engine
        from sqlalchemy.orm import Session
        import tempfile
        
        # Create test database
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
            db_path = f.name
        
        engine = create_engine(f"sqlite:///{db_path}")
        try:
            Base.metadata.create_all(engine)
            
            with Session(engine) as db:
                # Create parent
                parent = Parent(
                    id="parent-test", email="test@example.com",
                    password_hash=hash_password("TestPass123"),
                    full_name="Test Parent"
                )
                db.add(parent)
                db.commit()
                
                # Create child
                child = Child(id="child-test", parent_id=parent.id, name="Test Child", age=10)
                db.add(child)
                db.commit()
                
                # Create active policy
                policy = Policy(
                    id="policy-test", child_id=child.id, name="Test Policy", version=1,
                    is_active=True, weekday_limit_min=90, weekend_limit_min=150
                )
                db.add(policy)
                db.commit()
                
                # Create device
                device_token = "test-device-token-123456789012345678901234"
                device = Device(
                    id="device-test", child_id=child.id, name="Test Device",
                    device_token_hash=_hash_token(device_token),
                    applied_policy_version=0
                )
                db.add(device)
                db.commit()
                
                # Test Agent API
                def override_get_db():
                    try:
                        yield db
                    finally:
                        pass
                
                main_module.app.dependency_overrides[get_db] = override_get_db
                client = TestClient(main_module.app)
                
                response = client.get(
                    "/api/agent/policy",
                    headers={"Authorization": f"Bearer {device_token}"}
                )
                
                assert response.status_code == 200
                data = response.json()
                assert data["signature_algorithm"] == "Ed25519"
                assert data["key_id"] == "ed25519-prod-v1"
        finally:
            main_module.app.dependency_overrides.clear()
            engine.dispose()
            import os
            os.unlink(db_path)


class TestPolicyIntegrityProduction:
    """Tests for policy integrity functions in production."""

    def test_get_policy_integrity_info_hmac_raises_in_production(self, monkeypatch):
        """get_policy_integrity_info with HMAC raises in production."""
        private_key_b64, public_key_b64 = _generate_ed25519_keys()
        
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.setenv("POLICY_ED25519_PRIVATE_KEY_B64", private_key_b64)
        monkeypatch.setenv("POLICY_ED25519_PUBLIC_KEY_B64", public_key_b64)
        monkeypatch.setenv("POLICY_SIGNING_KEY_ID", "ed25519-test-v1")
        monkeypatch.setenv("POLICY_SIGNING_SECRET", "production-secret")
        monkeypatch.setenv("ALLOWED_ORIGINS", "https://example.com")
        
        from importlib import reload
        import backend.app.core.config as config_module
        reload(config_module)
        import backend.app.services.policy_integrity as integrity_module
        reload(integrity_module)
        
        from backend.app.models import Policy
        policy = Policy(
            id="test-policy", child_id="test-child", name="Test", version=1,
            is_active=True, weekday_limit_min=90, weekend_limit_min=150
        )
        
        with pytest.raises(Exception, match="HMAC is not allowed in production"):
            integrity_module.get_policy_integrity_info(policy, algorithm="hmac")

    def test_sign_policy_hmac_raises_in_production(self, monkeypatch):
        """sign_policy with HMAC raises in production."""
        private_key_b64, public_key_b64 = _generate_ed25519_keys()
        
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.setenv("POLICY_ED25519_PRIVATE_KEY_B64", private_key_b64)
        monkeypatch.setenv("POLICY_ED25519_PUBLIC_KEY_B64", public_key_b64)
        monkeypatch.setenv("POLICY_SIGNING_KEY_ID", "ed25519-test-v1")
        monkeypatch.setenv("POLICY_SIGNING_SECRET", "production-secret")
        monkeypatch.setenv("ALLOWED_ORIGINS", "https://example.com")
        
        from importlib import reload
        import backend.app.core.config as config_module
        reload(config_module)
        import backend.app.services.policy_integrity as integrity_module
        reload(integrity_module)
        
        from backend.app.models import Policy
        policy = Policy(
            id="test-policy", child_id="test-child", name="Test", version=1,
            is_active=True, weekday_limit_min=90, weekend_limit_min=150
        )
        
        with pytest.raises(Exception, match="HMAC signing is not allowed in production"):
            integrity_module.sign_policy(policy, algorithm="hmac")

    def test_verify_policy_signature_hmac_raises_in_production(self, monkeypatch):
        """verify_policy_signature with HMAC raises in production."""
        private_key_b64, public_key_b64 = _generate_ed25519_keys()
        
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.setenv("POLICY_ED25519_PRIVATE_KEY_B64", private_key_b64)
        monkeypatch.setenv("POLICY_ED25519_PUBLIC_KEY_B64", public_key_b64)
        monkeypatch.setenv("POLICY_SIGNING_KEY_ID", "ed25519-test-v1")
        monkeypatch.setenv("POLICY_SIGNING_SECRET", "production-secret")
        monkeypatch.setenv("ALLOWED_ORIGINS", "https://example.com")
        
        from importlib import reload
        import backend.app.core.config as config_module
        reload(config_module)
        import backend.app.services.policy_integrity as integrity_module
        reload(integrity_module)
        
        from backend.app.models import Policy
        policy = Policy(
            id="test-policy", child_id="test-child", name="Test", version=1,
            is_active=True, weekday_limit_min=90, weekend_limit_min=150
        )
        
        with pytest.raises(Exception, match="HMAC verification is not allowed in production"):
            integrity_module.verify_policy_signature(policy, "dummy", algorithm="hmac")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
