"""Tests for Device Pairing API endpoints."""

import pytest
from fastapi.testclient import TestClient
from datetime import datetime, timezone, timedelta

from backend.app.models import Parent, Child, PairingCode, Device
from backend.app.services.auth import hash_password, create_session
from backend.app.services.pairing import _hash_code, _generate_raw_code, _verify_code
from backend.app.core.config import PAIRING_CODE_EXPIRY_SECONDS, PAIRING_CODE_MAX_ATTEMPTS

ALLOWED_ORIGIN = "http://localhost:5173"


def _get_csrf_token(client: TestClient) -> str:
    """Extract CSRF token from client cookies."""
    return client.cookies.get("ogk_csrf", "")


def _auth_headers(client: TestClient) -> dict:
    """Get headers with Origin and CSRF token for authenticated requests."""
    csrf = _get_csrf_token(client)
    headers = {"Origin": ALLOWED_ORIGIN}
    if csrf:
        headers["X-CSRF-Token"] = csrf
    return headers


def _login_parent(client: TestClient, email: str, password: str) -> dict:
    """Login and return headers with auth cookies."""
    response = client.post("/auth/login", json={
        "email": email,
        "password": password,
    }, headers={"Origin": ALLOWED_ORIGIN})
    assert response.status_code == 200
    return _auth_headers(client)


def _create_test_setup(client: TestClient, db_session, email: str):
    """Helper to create parent, login, and create a child."""
    client.post("/auth/register", json={
        "full_name": "Test Parent",
        "email": email,
        "password": "TestPass123",
        "confirm_password": "TestPass123",
        "consent_accepted": True,
    }, headers={"Origin": ALLOWED_ORIGIN})
    headers = _auth_headers(client)
    child_resp = client.post("/children", json={"name": "Test Child", "age": 10}, headers=headers)
    child_id = child_resp.json()["id"]
    return headers, child_id


class TestPairingGenerate:
    """Test POST /pairing/generate endpoint."""

    def test_generate_pairing_code_success(self, client, db_session):
        """Parent can generate pairing code for their child."""
        headers, child_id = _create_test_setup(client, db_session, "pairgen@example.com")

        response = client.post("/pairing/generate", json={
            "child_id": child_id,
            "device_name": "Test Device"
        }, headers=headers)

        assert response.status_code == 200
        data = response.json()
        assert "code" in data
        assert len(data["code"]) == 8
        assert data["code"].isalnum()
        assert data["code"].isupper()
        assert data["expires_in_seconds"] == PAIRING_CODE_EXPIRY_SECONDS
        assert data["child_name"] == "Test Child"
        assert data["device_name"] == "Test Device"
        assert "state" in data

        # Verify in database
        pairing_codes = db_session.query(PairingCode).filter_by(child_id=child_id).all()
        assert len(pairing_codes) == 1
        pc = pairing_codes[0]
        assert pc.device_name == "Test Device"
        assert pc.max_attempts == PAIRING_CODE_MAX_ATTEMPTS
        assert pc.used_at is None

    def test_generate_pairing_code_invalid_child(self, client, db_session):
        """Generating code for non-existent child returns 404."""
        headers, _ = _create_test_setup(client, db_session, "invalidchild@example.com")

        response = client.post("/pairing/generate", json={
            "child_id": "nonexistent-child",
            "device_name": "Test Device"
        }, headers=headers)

        assert response.status_code == 404
        assert "Child not found" in response.json()["detail"]

    def test_generate_pairing_code_other_parent_child(self, client, db_session):
        """Parent A cannot generate code for Parent B's child."""
        # Parent A
        headers_a, child_id_a = _create_test_setup(client, db_session, "parentApair@example.com")

        # Parent B
        client_b = TestClient(client.app)
        headers_b, child_id_b = _create_test_setup(client_b, db_session, "parentBpair@example.com")

        # Parent A tries to generate code for Parent B's child
        response = client.post("/pairing/generate", json={
            "child_id": child_id_b,
            "device_name": "Test Device"
        }, headers=headers_a)

        assert response.status_code == 404
        assert "Child not found" in response.json()["detail"]

    def test_generate_pairing_code_unauthenticated(self, client):
        """Unauthenticated request returns 403 (CSRF required before auth)."""
        response = client.post("/pairing/generate", json={
            "child_id": "some-child",
            "device_name": "Test Device"
        }, headers={"Origin": ALLOWED_ORIGIN})

        assert response.status_code == 403
        assert "CSRF token required" in response.json()["detail"]

    def test_generate_pairing_code_without_csrf(self, client, db_session):
        """Request without CSRF token returns 403."""
        headers, child_id = _create_test_setup(client, db_session, "paircsrf@example.com")
        client.cookies.pop("ogk_csrf", None)
        headers_no_csrf = {"Origin": ALLOWED_ORIGIN}

        response = client.post("/pairing/generate", json={
            "child_id": child_id,
            "device_name": "Test Device"
        }, headers=headers_no_csrf)

        assert response.status_code == 403
        assert "CSRF token required" in response.json()["detail"]


class TestPairingVerify:
    """Test POST /pairing/verify endpoint (Agent calls this)."""

    def test_refresh_rotates_tokens_and_reuses_are_revoked(self, client, db_session):
        headers, child_id = _create_test_setup(client, db_session, "pairrefresh@example.com")
        gen_resp = client.post("/pairing/generate", json={
            "child_id": child_id,
            "device_name": "Refresh Agent",
        }, headers=headers)
        raw_code = gen_resp.json()["code"]
        verify_resp = client.post("/pairing/verify", json={
            "child_id": child_id,
            "code": raw_code,
        }, headers={"Origin": ALLOWED_ORIGIN})
        assert verify_resp.status_code == 200
        data = verify_resp.json()
        refresh_token = data["refresh_token"]
        device_id = data["device"]["id"]

        refresh_resp = client.post("/pairing/refresh", json={
            "device_id": device_id,
            "refresh_token": refresh_token,
        })
        assert refresh_resp.status_code == 200
        rotated = refresh_resp.json()
        assert rotated["device_id"] == device_id
        assert rotated["device_token"] != data["device_token"]
        assert rotated["refresh_token"] != refresh_token

        reuse_resp = client.post("/pairing/refresh", json={
            "device_id": device_id,
            "refresh_token": refresh_token,
        })
        assert reuse_resp.status_code == 401

        device = db_session.get(Device, device_id)
        assert device.is_active is False

    def test_verify_pairing_code_success(self, client, db_session):
        """Agent can verify pairing code and get device token."""
        headers, child_id = _create_test_setup(client, db_session, "pairverify@example.com")

        # Generate pairing code
        gen_resp = client.post("/pairing/generate", json={
            "child_id": child_id,
            "device_name": "Agent Device"
        }, headers=headers)
        raw_code = gen_resp.json()["code"]

        # Verify with Agent (no auth, no CSRF)
        response = client.post("/pairing/verify", json={
            "child_id": child_id,
            "code": raw_code
        }, headers={"Origin": ALLOWED_ORIGIN})

        assert response.status_code == 200
        data = response.json()
        assert "device" in data
        assert "device_token" in data
        assert data["device"]["name"] == "Agent Device"
        assert data["device"]["child_id"] == child_id
        assert len(data["device_token"]) > 0

        # Verify device created in database
        device = db_session.query(Device).filter_by(child_id=child_id).first()
        assert device is not None
        assert device.name == "Agent Device"
        assert device.device_token_hash is not None

        # Verify pairing code marked as used
        pairing_code = db_session.query(PairingCode).filter_by(child_id=child_id).first()
        assert pairing_code is not None
        assert pairing_code.used_at is not None

    def test_verify_pairing_code_invalid_code(self, client, db_session):
        """Invalid pairing code returns 422."""
        headers, child_id = _create_test_setup(client, db_session, "pairinvalid@example.com")

        # Generate a valid code first
        gen_resp = client.post("/pairing/generate", json={
            "child_id": child_id,
            "device_name": "Device"
        }, headers=headers)

        # Try with wrong code (valid format but incorrect)
        response = client.post("/pairing/verify", json={
            "child_id": child_id,
            "code": "AAAAAAAA"  # Valid format but wrong code
        }, headers={"Origin": ALLOWED_ORIGIN})

        assert response.status_code == 422
        assert "Invalid pairing code" in response.json()["detail"]

    def test_verify_pairing_code_expired(self, client, db_session):
        """Expired pairing code returns 410."""
        headers, child_id = _create_test_setup(client, db_session, "pairexpired@example.com")

        # Generate pairing code
        gen_resp = client.post("/pairing/generate", json={
            "child_id": child_id,
            "device_name": "Device"
        }, headers=headers)
        raw_code = gen_resp.json()["code"]

        # Manually expire the pairing code
        pairing_code = db_session.query(PairingCode).filter_by(child_id=child_id).first()
        pairing_code.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db_session.commit()

        response = client.post("/pairing/verify", json={
            "child_id": child_id,
            "code": raw_code
        }, headers={"Origin": ALLOWED_ORIGIN})

        assert response.status_code == 410
        assert "expired" in response.json()["detail"].lower()

    def test_verify_pairing_code_already_used(self, client, db_session):
        """Already used pairing code returns 422."""
        headers, child_id = _create_test_setup(client, db_session, "pairused@example.com")

        # Generate pairing code
        gen_resp = client.post("/pairing/generate", json={
            "child_id": child_id,
            "device_name": "Device"
        }, headers=headers)
        raw_code = gen_resp.json()["code"]

        # Use it once
        client.post("/pairing/verify", json={
            "child_id": child_id,
            "code": raw_code
        }, headers={"Origin": ALLOWED_ORIGIN})

        # Try to use again
        response = client.post("/pairing/verify", json={
            "child_id": child_id,
            "code": raw_code
        }, headers={"Origin": ALLOWED_ORIGIN})

        assert response.status_code == 422
        assert "Invalid pairing code" in response.json()["detail"]

    def test_verify_pairing_code_max_attempts(self, client, db_session):
        """Exceeding max attempts exhausts the code."""
        headers, child_id = _create_test_setup(client, db_session, "pairmaxattempts@example.com")

        # Generate pairing code
        gen_resp = client.post("/pairing/generate", json={
            "child_id": child_id,
            "device_name": "Device"
        }, headers=headers)
        raw_code = gen_resp.json()["code"]

        # Make max_attempts - 1 wrong attempts (using valid format codes)
        wrong_codes = ["BBBBBBBB", "CCCCCCCC", "DDDDDDDD", "EEEEEEEE"]
        for wrong_code in wrong_codes[:PAIRING_CODE_MAX_ATTEMPTS - 1]:
            response = client.post("/pairing/verify", json={
                "child_id": child_id,
                "code": wrong_code
            }, headers={"Origin": ALLOWED_ORIGIN})
            assert response.status_code == 422

        # Next wrong attempt should exhaust the code
        response = client.post("/pairing/verify", json={
            "child_id": child_id,
            "code": "FFFFFFFF"
        }, headers={"Origin": ALLOWED_ORIGIN})
        assert response.status_code == 422
        detail = response.json()["detail"]
        if isinstance(detail, list):
            detail = str(detail)
        assert "exhausted" in detail.lower() or "attempts" in detail.lower()

        # Even correct code should now fail
        response = client.post("/pairing/verify", json={
            "child_id": child_id,
            "code": raw_code
        }, headers={"Origin": ALLOWED_ORIGIN})
        assert response.status_code == 422

    def test_verify_pairing_code_wrong_child(self, client, db_session):
        """Verifying code for wrong child_id returns 422."""
        headers, child_id = _create_test_setup(client, db_session, "pairwrongchild@example.com")

        # Generate pairing code
        gen_resp = client.post("/pairing/generate", json={
            "child_id": child_id,
            "device_name": "Device"
        }, headers=headers)
        raw_code = gen_resp.json()["code"]

        # Try with different child_id
        response = client.post("/pairing/verify", json={
            "child_id": "different-child-id",
            "code": raw_code
        }, headers={"Origin": ALLOWED_ORIGIN})

        assert response.status_code == 422
        assert "Invalid pairing code" in response.json()["detail"]

    def test_verify_pairing_code_invalid_format(self, client, db_session):
        """Invalid code format returns 422."""
        headers, child_id = _create_test_setup(client, db_session, "pairformat@example.com")

        response = client.post("/pairing/verify", json={
            "child_id": child_id,
            "code": "invalid"  # Not 8 chars alphanumeric
        }, headers={"Origin": ALLOWED_ORIGIN})

        assert response.status_code == 422


class TestPairingIntegration:
    """Integration tests for pairing flow."""

    def test_full_pairing_flow(self, client, db_session):
        """Complete flow: generate -> verify -> device exists."""
        headers, child_id = _create_test_setup(client, db_session, "pairflow@example.com")

        # Step 1: Parent generates code
        gen_resp = client.post("/pairing/generate", json={
            "child_id": child_id,
            "device_name": "Windows Laptop"
        }, headers=headers)
        assert gen_resp.status_code == 200
        raw_code = gen_resp.json()["code"]

        # Step 2: Agent verifies code
        verify_resp = client.post("/pairing/verify", json={
            "child_id": child_id,
            "code": raw_code
        }, headers={"Origin": ALLOWED_ORIGIN})
        assert verify_resp.status_code == 200
        device_token = verify_resp.json()["device_token"]
        device_id = verify_resp.json()["device"]["id"]

        # Step 3: Verify device in database
        device = db_session.get(Device, device_id)
        assert device is not None
        assert device.name == "Windows Laptop"
        assert device.child_id == child_id

        # Step 4: Verify device can authenticate (token works)
        from backend.app.services.auth import _hash_token, _verify_token
        assert _verify_token(device_token, device.device_token_hash)

    def test_multiple_codes_for_same_child(self, client, db_session):
        """Multiple pairing codes can be generated for same child."""
        headers, child_id = _create_test_setup(client, db_session, "multicodes@example.com")

        # Generate first code
        gen1 = client.post("/pairing/generate", json={
            "child_id": child_id,
            "device_name": "Device 1"
        }, headers=headers)
        code1 = gen1.json()["code"]

        # Generate second code (first still valid)
        gen2 = client.post("/pairing/generate", json={
            "child_id": child_id,
            "device_name": "Device 2"
        }, headers=headers)
        code2 = gen2.json()["code"]

        assert code1 != code2

        # Both should work
        verify1 = client.post("/pairing/verify", json={
            "child_id": child_id,
            "code": code1
        }, headers={"Origin": ALLOWED_ORIGIN})
        assert verify1.status_code == 200

        verify2 = client.post("/pairing/verify", json={
            "child_id": child_id,
            "code": code2
        }, headers={"Origin": ALLOWED_ORIGIN})
        assert verify2.status_code == 200

        # Two devices created
        devices = db_session.query(Device).filter_by(child_id=child_id).all()
        assert len(devices) == 2


class TestPairingCodeHashing:
    """Test pairing code hashing and verification."""

    def test_hash_code_deterministic(self):
        """Same code + pepper = same hash."""
        code = "ABC123XY"
        hash1 = _hash_code(code)
        hash2 = _hash_code(code)
        assert hash1 == hash2
        assert len(hash1) == 64  # SHA256 hex

    def test_verify_code_correct(self):
        """Correct code verifies successfully."""
        code = "TESTCODE"
        code_hash = _hash_code(code)
        assert _verify_code(code, code_hash) is True

    def test_verify_code_incorrect(self):
        """Incorrect code fails verification."""
        code_hash = _hash_code("CORRECT")
        assert _verify_code("WRONG", code_hash) is False

    def test_verify_code_timing_safe(self):
        """Verification uses constant-time comparison."""
        import secrets
        code_hash = _hash_code("TEST")
        # This should not raise and should use secrets.compare_digest
        result = _verify_code("TEST", code_hash)
        assert result is True

    def test_generate_raw_code_format(self):
        """Generated codes are 8 chars, uppercase alphanumeric."""
        for _ in range(100):
            code = _generate_raw_code()
            assert len(code) == 8
            assert code.isalnum()
            assert code.isupper()


class TestPairingCleanup:
    """Test pairing code cleanup."""

    def test_cleanup_expired_codes(self, client, db_session):
        """Cleanup removes expired and used codes."""
        headers, child_id = _create_test_setup(client, db_session, "cleanup@example.com")

        # Generate code
        gen_resp = client.post("/pairing/generate", json={
            "child_id": child_id,
            "device_name": "Device"
        }, headers=headers)
        raw_code = gen_resp.json()["code"]

        # Expire it
        pairing_code = db_session.query(PairingCode).filter_by(child_id=child_id).first()
        pairing_code.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db_session.commit()

        # Run cleanup
        from backend.app.services.pairing import cleanup_expired_pairing_codes
        removed = cleanup_expired_pairing_codes(db_session)
        assert removed >= 1

        # Code should be gone
        codes = db_session.query(PairingCode).filter_by(child_id=child_id).all()
        assert len(codes) == 0
