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


def _native_agent_headers(device_token: str) -> dict:
    """Headers a native httpx Agent actually sends: Bearer token only.

    No Origin, no Referer, no cookies/CSRF (Task 8.3.4).
    """
    return {"Authorization": f"Bearer {device_token}"}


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

    def test_pending_data_wipe_is_returned_and_cleared_by_ack(self, client, db_session):
        headers, child_id, device_id, device_token = _create_test_setup(
            client, db_session, "heartbeatwipe@example.com"
        )
        device = db_session.get(Device, device_id)
        wipe_requested_at = datetime.now(timezone.utc)
        device.pending_data_wipe_at = wipe_requested_at
        db_session.commit()

        response = client.post(
            "/heartbeat",
            json={"policy_version": 0},
            headers=_native_agent_headers(device_token),
        )
        assert response.status_code == 200
        pending_at = response.json()["pending_data_wipe_at"]
        assert pending_at is not None

        ack_response = client.post(
            "/heartbeat",
            json={
                "policy_version": 0,
                "data_wipe_completed_at": pending_at,
            },
            headers=_native_agent_headers(device_token),
        )
        assert ack_response.status_code == 200
        assert ack_response.json()["pending_data_wipe_at"] is None
        db_session.refresh(device)
        assert device.pending_data_wipe_at is None

    def test_wipe_ack_mismatched_request_is_rejected(self, client, db_session):
        headers, child_id, device_id, device_token = _create_test_setup(
            client, db_session, "heartbeatwipe-mismatch@example.com"
        )
        device = db_session.get(Device, device_id)
        device.pending_data_wipe_at = datetime.now(timezone.utc)
        db_session.commit()

        mismatch_at = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
        response = client.post(
            "/heartbeat",
            json={"policy_version": 0, "data_wipe_completed_at": mismatch_at},
            headers=_native_agent_headers(device_token),
        )

        assert response.status_code == 409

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
        """Heartbeat doesn't require CSRF (uses Bearer token).

        Updated for Task 8.3.4: the request now uses the native-Agent
        header shape (Bearer only, no Origin/Referer/CSRF) instead of
        a simulated browser Origin.
        """
        headers, child_id, device_id, device_token = _create_test_setup(
            client, db_session, "heartbeatcsrf@example.com"
        )

        # No CSRF token, Origin or Referer needed, just Bearer token
        response = client.post("/heartbeat", json={
            "policy_version": 0
        }, headers=_native_agent_headers(device_token))

        assert response.status_code == 200

    def test_heartbeat_ignores_origin_header(self, client, db_session):
        """Origin is ignored on the Bearer-token Agent surface.

        Replaces test_heartbeat_origin_validation, which asserted the
        old behaviour (403 on untrusted Origin). That behaviour was
        removed in Task 8.3.4: Origin validation is a browser/cookie
        CSRF protection (Dashboard require_csrf, unchanged), while a
        native Agent authenticates with its Device Token and sends
        no Origin at all. An Origin header, present or not, must
        therefore not affect the outcome.
        """
        headers, child_id, device_id, device_token = _create_test_setup(
            client, db_session, "heartbeatorigin@example.com"
        )

        response = client.post("/heartbeat", json={
            "policy_version": 0
        }, headers={
            "Origin": "http://evil.com",
            "Authorization": f"Bearer {device_token}"
        })

        assert response.status_code == 200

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


class TestNativeAgentHeartbeat:
    """Native Agent (httpx) shape: Bearer token, no Origin/Referer/CSRF."""

    def test_valid_token_without_origin_or_referer_succeeds(self, client, db_session):
        """Valid Device Token without Origin/Referer returns 200."""
        headers, child_id, device_id, device_token = _create_test_setup(
            client, db_session, "nativeok@example.com"
        )

        response = client.post("/heartbeat", json={
            "policy_version": 0,
            "agent_version": "1.0.0",
        }, headers=_native_agent_headers(device_token))

        assert response.status_code == 200

    def test_valid_token_without_referer_succeeds(self, client, db_session):
        """Referer is not required (only Authorization is sent)."""
        headers, child_id, device_id, device_token = _create_test_setup(
            client, db_session, "nativenoreferer@example.com"
        )

        # TestClient sends no Referer by default
        response = client.post("/heartbeat", json={
            "policy_version": 0
        }, headers={
            "Authorization": f"Bearer {device_token}",
            "Origin": ALLOWED_ORIGIN,
        })

        assert response.status_code == 200

    def test_valid_token_with_only_referer_succeeds(self, client, db_session):
        """No Origin header (Referer alone present) still succeeds."""
        headers, child_id, device_id, device_token = _create_test_setup(
            client, db_session, "nativeonlyreferer@example.com"
        )

        response = client.post("/heartbeat", json={
            "policy_version": 0
        }, headers={
            "Authorization": f"Bearer {device_token}",
            "Referer": ALLOWED_ORIGIN + "/",
        })

        assert response.status_code == 200

    def test_invalid_token_without_origin_returns_401_and_does_not_update_device(
        self, client, db_session
    ):
        """Invalid token (native shape) is rejected and mutates nothing."""
        headers, child_id, device_id, device_token = _create_test_setup(
            client, db_session, "nativeinvalid@example.com"
        )
        device = db_session.get(Device, device_id)
        device.agent_version = "1.0.0"
        device.applied_policy_version = 3
        db_session.commit()
        last_seen_before = device.last_seen_at

        response = client.post("/heartbeat", json={
            "policy_version": 9,
            "agent_version": "evil",
        }, headers=_native_agent_headers("invalid-token"))

        assert response.status_code == 401
        db_session.refresh(device)
        assert device.agent_version == "1.0.0"
        assert device.applied_policy_version == 3
        assert device.last_seen_at == last_seen_before

    def test_missing_token_without_origin_returns_401_and_does_not_update_device(
        self, client, db_session
    ):
        """Missing token (native shape) is rejected and mutates nothing."""
        headers, child_id, device_id, device_token = _create_test_setup(
            client, db_session, "nativemissing@example.com"
        )
        device = db_session.get(Device, device_id)
        device.agent_version = "1.0.0"
        device.applied_policy_version = 3
        db_session.commit()
        last_seen_before = device.last_seen_at

        response = client.post("/heartbeat", json={
            "policy_version": 9,
            "agent_version": "evil",
        }, headers={})

        assert response.status_code == 401
        db_session.refresh(device)
        assert device.agent_version == "1.0.0"
        assert device.applied_policy_version == 3
        assert device.last_seen_at == last_seen_before

    def test_invalid_request_body_does_not_update_device(self, client, db_session):
        """A request failing validation (422) mutates nothing."""
        headers, child_id, device_id, device_token = _create_test_setup(
            client, db_session, "nativebadbody@example.com"
        )
        device = db_session.get(Device, device_id)
        device.agent_version = "1.0.0"
        device.applied_policy_version = 3
        db_session.commit()
        last_seen_before = device.last_seen_at

        response = client.post("/heartbeat", json={
            "policy_version": -1,
            "agent_version": "evil",
        }, headers=_native_agent_headers(device_token))

        assert response.status_code == 422
        db_session.refresh(device)
        assert device.agent_version == "1.0.0"
        assert device.applied_policy_version == 3
        assert device.last_seen_at == last_seen_before


class TestHeartbeatPolicyUpdatedLogic:
    """policy_updated is computed from the pre-request recorded version."""

    def _set_applied_version(self, db_session, device_id, version):
        device = db_session.get(Device, device_id)
        device.applied_policy_version = version
        db_session.commit()
        return device

    def _add_active_policy(self, db_session, child_id, version):
        policy = Policy(
            id=f"policy-v{version}", child_id=child_id, name=f"Policy v{version}",
            version=version, is_active=True,
            weekday_limit_min=60, weekend_limit_min=120,
        )
        db_session.add(policy)
        db_session.commit()
        return policy

    def test_applied_v1_backend_v2_reports_update(self, client, db_session):
        """Recorded v1 + active v2 + Agent reports v1 -> policy_updated."""
        headers, child_id, device_id, device_token = _create_test_setup(
            client, db_session, "policyv1v2@example.com"
        )
        self._set_applied_version(db_session, device_id, 1)
        self._add_active_policy(db_session, child_id, 2)

        response = client.post("/heartbeat", json={
            "policy_version": 1
        }, headers=_native_agent_headers(device_token))

        assert response.status_code == 200
        data = response.json()
        assert data["policy_version"] == 2
        assert data["policy_updated"] is True

    def test_applied_latest_reports_no_update(self, client, db_session):
        """Recorded version == latest active version -> no update."""
        headers, child_id, device_id, device_token = _create_test_setup(
            client, db_session, "policylatest@example.com"
        )
        self._set_applied_version(db_session, device_id, 2)
        self._add_active_policy(db_session, child_id, 2)

        response = client.post("/heartbeat", json={
            "policy_version": 2
        }, headers=_native_agent_headers(device_token))

        assert response.status_code == 200
        data = response.json()
        assert data["policy_version"] == 2
        assert data["policy_updated"] is False

    def test_claimed_latest_version_does_not_mask_update(self, client, db_session):
        """The version claimed in this request is not proof of application.

        Recorded v1 + active v2, but the request claims v2: the update
        signal is still reported because it is computed from the
        pre-request recorded state. (Under the old logic the claimed
        version was stored first and this signal was lost.)
        """
        headers, child_id, device_id, device_token = _create_test_setup(
            client, db_session, "policyclaimed@example.com"
        )
        device = self._set_applied_version(db_session, device_id, 1)
        self._add_active_policy(db_session, child_id, 2)

        response = client.post("/heartbeat", json={
            "policy_version": 2,
            "is_locked": True,
        }, headers=_native_agent_headers(device_token))

        assert response.status_code == 200
        data = response.json()
        assert data["policy_version"] == 2
        assert data["policy_updated"] is True

        # Reported version is still stored as telemetry (existing
        # semantics), but Parent-authoritative state is untouched.
        db_session.refresh(device)
        assert device.applied_policy_version == 2
        assert device.is_locked is False

    def test_no_active_policy_reports_no_update_when_on_zero(self, client, db_session):
        """No active policy: latest is 0, recorded 0 -> no update."""
        headers, child_id, device_id, device_token = _create_test_setup(
            client, db_session, "policynone@example.com"
        )

        response = client.post("/heartbeat", json={
            "policy_version": 0
        }, headers=_native_agent_headers(device_token))

        assert response.status_code == 200
        data = response.json()
        assert data["policy_version"] == 0
        assert data["policy_updated"] is False


class TestDashboardCsrfUnaffected:
    """Removing Origin from Heartbeat must not weaken Dashboard CSRF.

    Dashboard cookie-session endpoints still go through require_csrf
    (Origin validation + X-CSRF-Token) in api/auth.py.
    """

    def test_dashboard_mutation_without_csrf_token_still_rejected(self, client, db_session):
        """POST /children with Origin but no CSRF header -> 403."""
        headers, child_id, device_id, device_token = _create_test_setup(
            client, db_session, "dashcsrf@example.com"
        )
        client.cookies.pop("ogk_csrf", None)

        response = client.post("/children", json={
            "name": "No CSRF Child"
        }, headers={"Origin": ALLOWED_ORIGIN})

        assert response.status_code == 403
        assert "CSRF token required" in response.json()["detail"]

    def test_dashboard_mutation_with_invalid_origin_still_rejected(self, client, db_session):
        """POST /children with a valid CSRF header but evil Origin -> 403."""
        headers, child_id, device_id, device_token = _create_test_setup(
            client, db_session, "dashorigin@example.com"
        )

        response = client.post("/children", json={
            "name": "Bad Origin Child"
        }, headers={**headers, "Origin": "http://evil.com"})

        assert response.status_code == 403
        assert "Invalid origin" in response.json()["detail"]
