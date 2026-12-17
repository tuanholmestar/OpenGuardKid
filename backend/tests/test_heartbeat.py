"""Tests for Device Heartbeat API endpoints."""

import pytest
from fastapi.testclient import TestClient
from datetime import datetime, timezone, timedelta

from backend.app.models import Parent, Child, Device, Policy
from backend.app.services.auth import hash_password, create_session, _hash_token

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
    """Helper to create parent, login, create child, and pair device."""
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

    # Generate pairing code
    gen_resp = client.post("/pairing/generate", json={
        "child_id": child_id,
        "device_name": "Test Device"
    }, headers=headers)
    raw_code = gen_resp.json()["code"]

    # Verify pairing code (Agent)
    verify_resp = client.post("/pairing/verify", json={
        "child_id": child_id,
        "code": raw_code
    }, headers={"Origin": ALLOWED_ORIGIN})
    device_token = verify_resp.json()["device_token"]
    device_id = verify_resp.json()["device"]["id"]

    return headers, child_id, device_id, device_token


def _device_auth_headers(device_token: str) -> dict:
    """Get headers with device token for Agent requests."""
    return {
        "Authorization": f"Bearer {device_token}",
        "Origin": ALLOWED_ORIGIN,
    }


class TestHeartbeat:
    """Test POST /heartbeat endpoint."""

    def test_heartbeat_success(self, client, db_session):
        """Agent can send heartbeat and get policy version."""
        headers, child_id, device_id, device_token = _create_test_setup(
            client, db_session, "heartbeat@example.com"
        )

        response = client.post("/heartbeat", json={
            "policy_version": 0,
            "agent_version": "1.0.0",
            "os_version": "Windows 11",
            "ip_address": "192.168.1.100"
        }, headers=_device_auth_headers(device_token))

        assert response.status_code == 200
        data = response.json()
        assert "policy_version" in data
        assert "policy_updated" in data
        assert "commands" in data
        assert "server_time" in data
        assert data["policy_version"] == 0
        assert data["policy_updated"] is False

        # Verify device updated in database
        device = db_session.get(Device, device_id)
        assert device.last_seen_at is not None
        assert device.agent_version == "1.0.0"
        assert device.os_version == "Windows 11"
        assert device.ip_address == "192.168.1.100"

    def test_heartbeat_ignores_agent_reported_lock_status(self, client, db_session):
        """Agent-reported is_locked/lock_message is IGNORED (Backend-authoritative).
        
        These fields can only be changed via Parent Command API.
        """
        headers, child_id, device_id, device_token = _create_test_setup(
            client, db_session, "heartbeatstatus@example.com"
        )

        # Send heartbeat with lock status (should be ignored)
        response = client.post("/heartbeat", json={
            "policy_version": 0,
            "is_locked": True,
            "lock_message": "Time limit reached"
        }, headers=_device_auth_headers(device_token))

        assert response.status_code == 200

        # Device lock state should NOT be changed by Agent
        device = db_session.get(Device, device_id)
        assert device.is_locked is False  # Default state unchanged
        assert device.lock_message is None

    def test_heartbeat_cannot_unlock_device(self, client, db_session):
        """Agent cannot unlock a device locked by Parent.
        
        Only Parent Command API can change lock state.
        """
        headers, child_id, device_id, device_token = _create_test_setup(
            client, db_session, "heartbeatunlock@example.com"
        )

        # Parent locks the device via Command API (simulate by direct DB update)
        device = db_session.get(Device, device_id)
        device.is_locked = True
        device.lock_message = "Locked by Parent"
        db_session.commit()

        # Agent sends heartbeat with is_locked=False (should be ignored)
        response = client.post("/heartbeat", json={
            "policy_version": 0,
            "is_locked": False
        }, headers=_device_auth_headers(device_token))

        assert response.status_code == 200

        # Device should remain locked (Parent's decision is authoritative)
        db_session.refresh(device)
        assert device.is_locked is True
        assert device.lock_message == "Locked by Parent"

    def test_heartbeat_policy_version_check(self, client, db_session):
        """Heartbeat detects policy version mismatch."""
        headers, child_id, device_id, device_token = _create_test_setup(
            client, db_session, "heartbeatpolicy@example.com"
        )

        # Create an active policy with version 2
        policy = Policy(
            id="policy-v2", child_id=child_id, name="Policy v2", version=2,
            is_active=True, weekday_limit_min=60, weekend_limit_min=120
        )
        db_session.add(policy)
        db_session.commit()

        # Agent reports version 0
        response = client.post("/heartbeat", json={
            "policy_version": 0
        }, headers=_device_auth_headers(device_token))

        assert response.status_code == 200
        data = response.json()
        assert data["policy_version"] == 2
        assert data["policy_updated"] is True

    def test_heartbeat_missing_authorization(self, client, db_session):
        """Missing Authorization header returns 401."""
        headers, child_id, device_id, device_token = _create_test_setup(
            client, db_session, "heartbeatauth@example.com"
        )

        response = client.post("/heartbeat", json={
            "policy_version": 0
        }, headers={"Origin": ALLOWED_ORIGIN})  # No Authorization header

        assert response.status_code == 401
        assert "Authorization header required" in response.json()["detail"]

    def test_heartbeat_invalid_token_format(self, client, db_session):
        """Invalid Authorization format returns 401."""
        headers, child_id, device_id, device_token = _create_test_setup(
            client, db_session, "heartbeatformat@example.com"
        )

        response = client.post("/heartbeat", json={
            "policy_version": 0
        }, headers={
            "Origin": ALLOWED_ORIGIN,
            "Authorization": "Basic invalid"
        })

        assert response.status_code == 401
        assert "Invalid authorization format" in response.json()["detail"]

    def test_heartbeat_invalid_token(self, client, db_session):
        """Invalid device token returns 401."""
        headers, child_id, device_id, device_token = _create_test_setup(
            client, db_session, "heartbeatinvalid@example.com"
        )

        response = client.post("/heartbeat", json={
            "policy_version": 0
        }, headers={
            "Origin": ALLOWED_ORIGIN,
            "Authorization": "Bearer invalid-token"
        })

        assert response.status_code == 401
        assert "Invalid device token" in response.json()["detail"]

    def test_heartbeat_revoked_device(self, client, db_session):
        """Revoked device (deleted) returns 401."""
        headers, child_id, device_id, device_token = _create_test_setup(
            client, db_session, "heartbeatrevoked@example.com"
        )

        # Delete the device
        db_session.delete(db_session.get(Device, device_id))
        db_session.commit()

        response = client.post("/heartbeat", json={
            "policy_version": 0
        }, headers=_device_auth_headers(device_token))

        assert response.status_code == 401
        assert "Invalid device token" in response.json()["detail"]

    def test_heartbeat_updates_last_seen_at(self, client, db_session):
        """Heartbeat updates last_seen_at timestamp."""
        headers, child_id, device_id, device_token = _create_test_setup(
            client, db_session, "heartbeatlastseen@example.com"
        )

        # Get initial last_seen_at
        device = db_session.get(Device, device_id)
        initial_seen = device.last_seen_at

        # Wait a moment
        import time
        time.sleep(0.1)

        # Send heartbeat
        response = client.post("/heartbeat", json={
            "policy_version": 0
        }, headers=_device_auth_headers(device_token))

        assert response.status_code == 200

        # Check last_seen_at updated
        db_session.refresh(device)
        assert device.last_seen_at is not None
        if initial_seen:
            assert device.last_seen_at >= initial_seen

    def test_heartbeat_ignores_agent_reported_pause(self, client, db_session):
        """Agent-reported paused_until is IGNORED (Backend-authoritative).
        
        Pause state can only be changed via Parent Command API.
        """
        headers, child_id, device_id, device_token = _create_test_setup(
            client, db_session, "heartbeatpaused@example.com"
        )

        pause_until = datetime.now(timezone.utc) + timedelta(hours=1)
        
        response = client.post("/heartbeat", json={
            "policy_version": 0,
            "paused_until": pause_until.isoformat()
        }, headers=_device_auth_headers(device_token))

        assert response.status_code == 200

        # Device pause state should NOT be changed by Agent
        device = db_session.get(Device, device_id)
        assert device.paused_until is None

    def test_heartbeat_used_today_min(self, client, db_session):
        """Heartbeat accepts used_today_min (optional)."""
        headers, child_id, device_id, device_token = _create_test_setup(
            client, db_session, "heartbeatused@example.com"
        )

        response = client.post("/heartbeat", json={
            "policy_version": 0,
            "used_today_min": 45
        }, headers=_device_auth_headers(device_token))

        assert response.status_code == 200


class TestHeartbeatAuth:
    """Test heartbeat authentication and security."""

    def test_heartbeat_csrf_not_required(self, client, db_session):
        """Heartbeat doesn't require CSRF (uses Bearer token)."""
        headers, child_id, device_id, device_token = _create_test_setup(
            client, db_session, "heartbeatcsrf@example.com"
        )

        # No CSRF token needed, just Bearer token
        response = client.post("/heartbeat", json={
            "policy_version": 0
        }, headers={
            "Origin": ALLOWED_ORIGIN,
            "Authorization": f"Bearer {device_token}"
        })

        assert response.status_code == 200

    def test_heartbeat_origin_validation(self, client, db_session):
        """Heartbeat validates Origin header."""
        headers, child_id, device_id, device_token = _create_test_setup(
            client, db_session, "heartbeatorigin@example.com"
        )

        response = client.post("/heartbeat", json={
            "policy_version": 0
        }, headers={
            "Origin": "http://evil.com",
            "Authorization": f"Bearer {device_token}"
        })

        assert response.status_code == 403
        assert "Invalid origin" in response.json()["detail"]

    def test_heartbeat_token_not_in_response(self, client, db_session):
        """Device token never returned in heartbeat response."""
        headers, child_id, device_id, device_token = _create_test_setup(
            client, db_session, "heartbeattoken@example.com"
        )

        response = client.post("/heartbeat", json={
            "policy_version": 0
        }, headers=_device_auth_headers(device_token))

        assert response.status_code == 200
        data = response.json()
        # Token should not be in response
        assert "device_token" not in str(data)
        assert "token" not in str(data).lower() or "policy_version" in str(data)


class TestHeartbeatCommands:
    """Test heartbeat command queue (future feature)."""

    def test_heartbeat_returns_empty_commands(self, client, db_session):
        """Heartbeat returns empty commands list by default."""
        headers, child_id, device_id, device_token = _create_test_setup(
            client, db_session, "heartbeatcmd@example.com"
        )

        response = client.post("/heartbeat", json={
            "policy_version": 0
        }, headers=_device_auth_headers(device_token))

        assert response.status_code == 200
        data = response.json()
        assert data["commands"] == []


class TestHeartbeatServerTime:
    """Test heartbeat server time response."""

    def test_heartbeat_returns_server_time(self, client, db_session):
        """Heartbeat returns server_time in ISO format."""
        headers, child_id, device_id, device_token = _create_test_setup(
            client, db_session, "heartbeattime@example.com"
        )

        before = datetime.now(timezone.utc)
        response = client.post("/heartbeat", json={
            "policy_version": 0
        }, headers=_device_auth_headers(device_token))
        after = datetime.now(timezone.utc)

        assert response.status_code == 200
        data = response.json()
        assert "server_time" in data
        
        server_time = datetime.fromisoformat(data["server_time"])
        assert before <= server_time <= after
