"""Tests for Device CRUD API endpoints."""

import pytest
from fastapi.testclient import TestClient
from datetime import datetime, timezone, timedelta

from backend.app.models import Parent, Child, Device
from backend.app.services.auth import hash_password, create_session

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


def _create_test_setup(client: TestClient, db_session, email: str, child_name: str = "Test Child"):
    """Helper to create parent, login, and create a child."""
    client.post("/auth/register", json={
        "full_name": "Test Parent",
        "email": email,
        "password": "TestPass123",
        "confirm_password": "TestPass123",
        "consent_accepted": True,
    }, headers={"Origin": ALLOWED_ORIGIN})
    headers = _auth_headers(client)
    child_resp = client.post("/children", json={"name": child_name, "age": 10}, headers=headers)
    child_id = child_resp.json()["id"]
    return headers, child_id


class TestDevicesList:
    """Test GET /devices endpoint."""

    def test_list_devices_empty(self, client, db_session):
        """Parent with no devices gets empty list."""
        headers, child_id = _create_test_setup(client, db_session, "listempty@example.com")
        response = client.get("/devices", headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert data["devices"] == []

    def test_list_devices_success(self, client, db_session):
        """Parent can list their devices."""
        headers, child_id = _create_test_setup(client, db_session, "listdev@example.com")

        # Create devices directly in DB with distinct timestamps (Windows clock can tie within ~15ms)
        now = datetime.now(timezone.utc)
        device1 = Device(
            id="dev-1",
            child_id=child_id,
            name="Device 1",
            device_token_hash="hash1",
            created_at=now - timedelta(seconds=10),
        )
        device2 = Device(
            id="dev-2",
            child_id=child_id,
            name="Device 2",
            device_token_hash="hash2",
            created_at=now,
        )
        db_session.add_all([device1, device2])
        db_session.commit()

        response = client.get("/devices", headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert len(data["devices"]) == 2
        # Should be ordered by created_at desc
        assert data["devices"][0]["name"] == "Device 2"
        assert data["devices"][1]["name"] == "Device 1"

    def test_list_devices_multiple_children(self, client, db_session):
        """Devices from multiple children are all listed."""
        headers, child_id1 = _create_test_setup(client, db_session, "multichild@example.com", "Child 1")
        
        # Create second child
        child_resp2 = client.post("/children", json={"name": "Child 2", "age": 8}, headers=headers)
        child_id2 = child_resp2.json()["id"]

        # Create devices for both children
        device1 = Device(id="dev-1", child_id=child_id1, name="Child1 Device", device_token_hash="hash1")
        device2 = Device(id="dev-2", child_id=child_id2, name="Child2 Device", device_token_hash="hash2")
        db_session.add_all([device1, device2])
        db_session.commit()

        response = client.get("/devices", headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert len(data["devices"]) == 2
        names = {d["name"] for d in data["devices"]}
        assert names == {"Child1 Device", "Child2 Device"}

    def test_list_devices_unauthenticated(self, client):
        """Unauthenticated request returns 401."""
        response = client.get("/devices", headers={"Origin": ALLOWED_ORIGIN})
        assert response.status_code == 401

    def test_list_devices_isolated_between_parents(self, client, db_session):
        """Parent A cannot see Parent B's devices."""
        # Parent A
        headers_a, child_id_a = _create_test_setup(client, db_session, "parenta@example.com")
        device_a = Device(id="dev-a", child_id=child_id_a, name="Device A", device_token_hash="hash_a")
        db_session.add(device_a)
        db_session.commit()

        # Parent B (new client)
        client_b = TestClient(client.app)
        headers_b, child_id_b = _create_test_setup(client_b, db_session, "parentb@example.com")
        device_b = Device(id="dev-b", child_id=child_id_b, name="Device B", device_token_hash="hash_b")
        db_session.add(device_b)
        db_session.commit()

        # Parent A lists - only sees their device
        response_a = client.get("/devices", headers=headers_a)
        assert len(response_a.json()["devices"]) == 1
        assert response_a.json()["devices"][0]["name"] == "Device A"

        # Parent B lists - only sees their device
        response_b = client_b.get("/devices", headers=headers_b)
        assert len(response_b.json()["devices"]) == 1
        assert response_b.json()["devices"][0]["name"] == "Device B"


class TestDevicesGet:
    """Test GET /devices/{device_id} endpoint."""

    def test_get_device_success(self, client, db_session):
        """Parent can get their own device details."""
        headers, child_id = _create_test_setup(client, db_session, "getdev@example.com")
        device = Device(id="test-device", child_id=child_id, name="Test Device", device_token_hash="hash")
        db_session.add(device)
        db_session.commit()

        response = client.get(f"/devices/{device.id}", headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert data["id"] == device.id
        assert data["name"] == "Test Device"
        assert data["child_id"] == child_id
        assert "device_token_hash" not in data

    def test_get_device_not_found(self, client, db_session):
        """Getting non-existent device returns 404."""
        headers, _ = _create_test_setup(client, db_session, "notfounddev@example.com")
        response = client.get("/devices/nonexistent-device-id", headers=headers)
        assert response.status_code == 404
        assert "Device not found" in response.json()["detail"]

    def test_get_other_parent_device_returns_404(self, client, db_session):
        """Parent A cannot get Parent B's device."""
        # Parent A
        headers_a, child_id_a = _create_test_setup(client, db_session, "parentAdev@example.com")
        device_a = Device(id="dev-a", child_id=child_id_a, name="Device A", device_token_hash="hash_a")
        db_session.add(device_a)
        db_session.commit()

        # Parent B
        client_b = TestClient(client.app)
        headers_b, _ = _create_test_setup(client_b, db_session, "parentBdev@example.com")

        # Parent B tries to access Parent A's device
        response = client_b.get(f"/devices/{device_a.id}", headers=headers_b)
        assert response.status_code == 404
        assert "Device not found" in response.json()["detail"]

    def test_get_device_unauthenticated(self, client):
        """Unauthenticated request returns 401."""
        response = client.get("/devices/some-device-id", headers={"Origin": ALLOWED_ORIGIN})
        assert response.status_code == 401


class TestDevicesStatus:
    """Test GET /devices/{device_id}/status endpoint."""

    def test_get_device_status_success(self, client, db_session):
        """Parent can get device status."""
        headers, child_id = _create_test_setup(client, db_session, "statusdev@example.com")
        device = Device(id="status-device", child_id=child_id, name="Status Device", 
                       device_token_hash="hash", agent_version="1.0.0", os_version="Windows 11",
                       last_seen_at=datetime.now(timezone.utc))
        db_session.add(device)
        db_session.commit()

        response = client.get(f"/devices/{device.id}/status?child_id={child_id}", headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert data["id"] == device.id
        assert data["name"] == "Status Device"
        assert data["online"] is True
        assert data["policy_version"] == 0

    def test_get_device_status_wrong_child_id(self, client, db_session):
        """Wrong child_id returns 404."""
        headers, child_id = _create_test_setup(client, db_session, "wrongchild@example.com")
        device = Device(id="status-device2", child_id=child_id, name="Status Device", device_token_hash="hash")
        db_session.add(device)
        db_session.commit()

        response = client.get(f"/devices/{device.id}/status?child_id=wrong-child-id", headers=headers)
        assert response.status_code == 404

    def test_get_device_status_offline(self, client, db_session):
        """Device not seen recently shows offline."""
        headers, child_id = _create_test_setup(client, db_session, "offlinedev@example.com")
        old_time = datetime.now(timezone.utc) - timedelta(minutes=10)
        device = Device(id="offline-device", child_id=child_id, name="Offline Device", 
                       device_token_hash="hash", last_seen_at=old_time)
        db_session.add(device)
        db_session.commit()

        response = client.get(f"/devices/{device.id}/status?child_id={child_id}", headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert data["online"] is False


class TestDevicesUpdate:
    """Test PATCH /devices/{device_id} endpoint."""

    def test_update_device_name_success(self, client, db_session):
        """Parent can update device name."""
        headers, child_id = _create_test_setup(client, db_session, "updatedev@example.com")
        device = Device(id="update-device", child_id=child_id, name="Original Name", device_token_hash="hash")
        db_session.add(device)
        db_session.commit()

        response = client.patch(f"/devices/{device.id}", json={"name": "Updated Name"}, headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert data["name"] == "Updated Name"

    def test_update_device_os_version(self, client, db_session):
        """Parent can update os_version."""
        headers, child_id = _create_test_setup(client, db_session, "updateos@example.com")
        device = Device(id="update-os", child_id=child_id, name="OS Device", device_token_hash="hash")
        db_session.add(device)
        db_session.commit()

        response = client.patch(f"/devices/{device.id}", json={"os_version": "Windows 10"}, headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert data["os_version"] == "Windows 10"

    def test_update_device_agent_version(self, client, db_session):
        """Parent can update agent_version."""
        headers, child_id = _create_test_setup(client, db_session, "updateagent@example.com")
        device = Device(id="update-agent", child_id=child_id, name="Agent Device", device_token_hash="hash")
        db_session.add(device)
        db_session.commit()

        response = client.patch(f"/devices/{device.id}", json={"agent_version": "2.0.0"}, headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert data["agent_version"] == "2.0.0"

    def test_update_device_partial(self, client, db_session):
        """Partial update works."""
        headers, child_id = _create_test_setup(client, db_session, "partialupdate@example.com")
        device = Device(id="partial-dev", child_id=child_id, name="Partial", 
                       os_version="Old OS", device_token_hash="hash")
        db_session.add(device)
        db_session.commit()

        response = client.patch(f"/devices/{device.id}", json={"name": "New Name"}, headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert data["name"] == "New Name"
        assert data["os_version"] == "Old OS"  # unchanged

    def test_update_other_parent_device_returns_404(self, client, db_session):
        """Parent A cannot update Parent B's device."""
        headers_a, child_id_a = _create_test_setup(client, db_session, "parentAupd@example.com")
        device_a = Device(id="dev-a-upd", child_id=child_id_a, name="Device A", device_token_hash="hash_a")
        db_session.add(device_a)
        db_session.commit()

        client_b = TestClient(client.app)
        headers_b, _ = _create_test_setup(client_b, db_session, "parentBupd@example.com")

        response = client_b.patch(f"/devices/{device_a.id}", json={"name": "Hacked"}, headers=headers_b)
        assert response.status_code == 404

    def test_update_device_invalid_name(self, client, db_session):
        """Invalid name returns 422."""
        headers, child_id = _create_test_setup(client, db_session, "invalidname@example.com")
        device = Device(id="invalid-name-dev", child_id=child_id, name="Valid", device_token_hash="hash")
        db_session.add(device)
        db_session.commit()

        response = client.patch(f"/devices/{device.id}", json={"name": ""}, headers=headers)
        assert response.status_code == 422

    def test_update_device_unauthenticated(self, client):
        """Unauthenticated request returns 403 (CSRF required)."""
        response = client.patch("/devices/some-id", json={"name": "Test"}, headers={"Origin": ALLOWED_ORIGIN})
        assert response.status_code == 403
        assert "CSRF token required" in response.json()["detail"]


class TestDevicesDelete:
    """Test DELETE /devices/{device_id} endpoint."""

    def test_legal_uninstall_requires_password_and_records_audit(self, client, db_session):
        headers, child_id = _create_test_setup(client, db_session, "legal-uninstall@example.com")
        device = Device(
            id="legal-uninstall-device",
            child_id=child_id,
            name="Legal Uninstall",
            device_token_hash="legal-hash",
            is_active=True,
        )
        db_session.add(device)
        db_session.commit()

        bad = client.post(
            f"/devices/{device.id}/legal-uninstall",
            json={"password": "WrongPassword123"},
            headers=headers,
        )
        assert bad.status_code == 403
        db_session.refresh(device)
        assert device.is_active is True

        good = client.post(
            f"/devices/{device.id}/legal-uninstall",
            json={"password": "TestPass123"},
            headers=headers,
        )
        assert good.status_code == 200
        db_session.refresh(device)
        assert device.is_active is False

    def test_delete_device_success(self, client, db_session):
        """Parent can delete their own device."""
        headers, child_id = _create_test_setup(client, db_session, "deletedev@example.com")
        device = Device(id="delete-device", child_id=child_id, name="To Delete", device_token_hash="hash")
        db_session.add(device)
        db_session.commit()

        response = client.delete(f"/devices/{device.id}", headers=headers)
        assert response.status_code == 204

        # Verify device is deleted
        deleted = db_session.get(Device, device.id)
        assert deleted is None

    def test_delete_device_cascades_events(self, client, db_session):
        """Deleting device cascades to events."""
        from backend.app.models import Event, Policy
        from backend.app.models.types import utc_now

        headers, child_id = _create_test_setup(client, db_session, "cascadedev@example.com")
        device = Device(id="cascade-device", child_id=child_id, name="Cascade", device_token_hash="hash")
        
        # Create a policy for the event to reference
        policy = Policy(id="cascade-policy", child_id=child_id, name="Test Policy", version=1, is_active=True)
        
        event = Event(ts=utc_now(), device_id=device.id, child_id=child_id, 
                     type="app_start", subject="Chrome", duration_sec=0, policy_id=policy.id)
        db_session.add_all([device, policy, event])
        db_session.commit()

        response = client.delete(f"/devices/{device.id}", headers=headers)
        assert response.status_code == 204

        assert db_session.get(Device, device.id) is None
        assert db_session.get(Event, event.id) is None
        # Policy should remain (RESTRICT on policy->events prevents policy deletion, but event is deleted)
        assert db_session.get(Policy, policy.id) is not None

    def test_delete_other_parent_device_returns_404(self, client, db_session):
        """Parent A cannot delete Parent B's device."""
        headers_a, child_id_a = _create_test_setup(client, db_session, "parentAdel@example.com")
        device_a = Device(id="dev-a-del", child_id=child_id_a, name="Device A", device_token_hash="hash_a")
        db_session.add(device_a)
        db_session.commit()

        client_b = TestClient(client.app)
        headers_b, _ = _create_test_setup(client_b, db_session, "parentBdel@example.com")

        response = client_b.delete(f"/devices/{device_a.id}", headers=headers_b)
        assert response.status_code == 404

        # Verify device still exists
        assert db_session.get(Device, device_a.id) is not None

    def test_delete_nonexistent_device_returns_404(self, client, db_session):
        """Deleting non-existent device returns 404."""
        headers, _ = _create_test_setup(client, db_session, "deletenotfound@example.com")
        response = client.delete("/devices/nonexistent-device-id", headers=headers)
        assert response.status_code == 404

    def test_delete_device_unauthenticated(self, client):
        """Unauthenticated request returns 403 (CSRF required)."""
        response = client.delete("/devices/some-id", headers={"Origin": ALLOWED_ORIGIN})
        assert response.status_code == 403
        assert "CSRF token required" in response.json()["detail"]


class TestDevicesCommands:
    """Test POST /devices/{device_id}/commands endpoint."""

    def test_command_lock_success(self, client, db_session):
        """Lock command works."""
        headers, child_id = _create_test_setup(client, db_session, "lockdev@example.com")
        device = Device(id="lock-device", child_id=child_id, name="Lock Device", device_token_hash="hash")
        db_session.add(device)
        db_session.commit()

        response = client.post(f"/devices/{device.id}/commands", json={
            "child_id": child_id,
            "command": "lock",
            "message": "Time's up!"
        }, headers=headers)

        assert response.status_code == 200
        data = response.json()
        assert data["feedback_title"] == "Device Locked"
        assert "locked" in data["feedback_detail"].lower()

        # Verify device is locked
        db_session.refresh(device)
        assert device.is_locked is True
        assert device.lock_message == "Time's up!"

    def test_command_lock_requires_message(self, client, db_session):
        """Lock command requires message."""
        headers, child_id = _create_test_setup(client, db_session, "locknomsg@example.com")
        device = Device(id="lock-no-msg", child_id=child_id, name="Lock No Msg", device_token_hash="hash")
        db_session.add(device)
        db_session.commit()

        response = client.post(f"/devices/{device.id}/commands", json={
            "child_id": child_id,
            "command": "lock"
        }, headers=headers)

        assert response.status_code == 422
        assert "Message required" in response.json()["detail"]

    def test_command_unlock_success(self, client, db_session):
        """Unlock command works."""
        headers, child_id = _create_test_setup(client, db_session, "unlockdev@example.com")
        device = Device(id="unlock-device", child_id=child_id, name="Unlock Device", 
                       device_token_hash="hash", is_locked=True, lock_message="Locked")
        db_session.add(device)
        db_session.commit()

        response = client.post(f"/devices/{device.id}/commands", json={
            "child_id": child_id,
            "command": "unlock"
        }, headers=headers)

        assert response.status_code == 200
        data = response.json()
        assert data["feedback_title"] == "Device Unlocked"

        db_session.refresh(device)
        assert device.is_locked is False
        assert device.lock_message is None

    def test_command_bonus_15m(self, client, db_session):
        """Bonus 15m command works."""
        headers, child_id = _create_test_setup(client, db_session, "bonusdev@example.com")
        device = Device(id="bonus-device", child_id=child_id, name="Bonus Device", device_token_hash="hash")
        db_session.add(device)
        db_session.commit()

        response = client.post(f"/devices/{device.id}/commands", json={
            "child_id": child_id,
            "command": "bonus_15m"
        }, headers=headers)

        assert response.status_code == 200
        data = response.json()
        assert data["feedback_title"] == "Bonus Time Granted"

    def test_command_pause_2h(self, client, db_session):
        """Pause 2h command works."""
        headers, child_id = _create_test_setup(client, db_session, "pausedev@example.com")
        device = Device(id="pause-device", child_id=child_id, name="Pause Device", device_token_hash="hash")
        db_session.add(device)
        db_session.commit()

        response = client.post(f"/devices/{device.id}/commands", json={
            "child_id": child_id,
            "command": "pause_2h"
        }, headers=headers)

        assert response.status_code == 200
        data = response.json()
        assert data["feedback_title"] == "Device Paused"

        db_session.refresh(device)
        assert device.paused_until is not None

    def test_command_pause_2h_then_unlock_clears_paused_until(self, client, db_session):
        """pause_2h -> unlock clears paused_until as well as lock state."""
        headers, child_id = _create_test_setup(client, db_session, "pauseunlock@example.com")
        device = Device(id="pause-unlock-dev", child_id=child_id, name="Pause Unlock Device", device_token_hash="hash-pu")
        db_session.add(device)
        db_session.commit()

        pause_resp = client.post(f"/devices/{device.id}/commands", json={
            "child_id": child_id,
            "command": "pause_2h",
        }, headers=headers)
        assert pause_resp.status_code == 200
        db_session.refresh(device)
        assert device.paused_until is not None

        status_paused = client.get(f"/devices/{device.id}/status?child_id={child_id}", headers=headers)
        assert status_paused.status_code == 200
        assert status_paused.json()["paused_until"] is not None

        unlock_resp = client.post(f"/devices/{device.id}/commands", json={
            "child_id": child_id,
            "command": "unlock",
        }, headers=headers)
        assert unlock_resp.status_code == 200

        db_session.refresh(device)
        assert device.is_locked is False
        assert device.lock_message is None
        assert device.paused_until is None

        status_unlocked = client.get(f"/devices/{device.id}/status?child_id={child_id}", headers=headers)
        assert status_unlocked.status_code == 200
        assert status_unlocked.json()["paused_until"] is None
        assert status_unlocked.json()["is_locked"] is False

    def test_command_pause_2h_then_lock_clears_paused_until(self, client, db_session):
        """pause_2h -> lock clears stale paused_until while setting lock state."""
        headers, child_id = _create_test_setup(client, db_session, "pauselock@example.com")
        device = Device(id="pause-lock-dev", child_id=child_id, name="Pause Lock Device", device_token_hash="hash-pl")
        db_session.add(device)
        db_session.commit()

        pause_resp = client.post(f"/devices/{device.id}/commands", json={
            "child_id": child_id,
            "command": "pause_2h",
        }, headers=headers)
        assert pause_resp.status_code == 200
        db_session.refresh(device)
        assert device.paused_until is not None

        lock_resp = client.post(f"/devices/{device.id}/commands", json={
            "child_id": child_id,
            "command": "lock",
            "message": "Emergency bedtime lock",
        }, headers=headers)
        assert lock_resp.status_code == 200

        db_session.refresh(device)
        assert device.is_locked is True
        assert device.lock_message == "Emergency bedtime lock"
        assert device.paused_until is None

    def test_command_bonus_15m_persists_in_children_and_quota_usage(self, client, db_session):
        """bonus_15m persists daily bonus minutes and reflects in GET /children and GET /reports/quota-usage."""
        from backend.app.models import Policy

        headers, child_id = _create_test_setup(client, db_session, "bonuspersist@example.com")
        device = Device(id="bonus-persist-dev", child_id=child_id, name="Bonus Persist Device", device_token_hash="hash-bp")
        policy = Policy(
            id="bonus-persist-pol",
            child_id=child_id,
            name="Bonus Policy",
            version=1,
            is_active=True,
            weekday_limit_min=60,
            weekend_limit_min=120,
        )
        db_session.add_all([device, policy])
        db_session.commit()

        now = datetime.now(timezone.utc)
        base_limit = policy.weekday_limit_min if now.weekday() < 5 else policy.weekend_limit_min

        # Before bonus_15m
        initial_quota = client.get(f"/reports/quota-usage?child_id={child_id}", headers=headers)
        assert initial_quota.status_code == 200
        assert initial_quota.json()["bonus_today_min"] == 0
        assert initial_quota.json()["limit_min"] == base_limit

        # First bonus_15m (+15 min)
        resp1 = client.post(f"/devices/{device.id}/commands", json={
            "child_id": child_id,
            "command": "bonus_15m",
        }, headers=headers)
        assert resp1.status_code == 200

        children_resp = client.get("/children", headers=headers)
        assert children_resp.status_code == 200
        child_item = next(c for c in children_resp.json()["children"] if c["id"] == child_id)
        assert child_item["bonus_today_min"] == 15

        quota_resp = client.get(f"/reports/quota-usage?child_id={child_id}", headers=headers)
        assert quota_resp.status_code == 200
        quota_data = quota_resp.json()
        assert quota_data["bonus_today_min"] == 15
        assert quota_data["limit_min"] == base_limit + 15
        assert quota_data["remaining_min"] == base_limit + 15

        # Second bonus_15m (+30 min cumulative today)
        resp2 = client.post(f"/devices/{device.id}/commands", json={
            "child_id": child_id,
            "command": "bonus_15m",
        }, headers=headers)
        assert resp2.status_code == 200

        children_resp2 = client.get("/children", headers=headers)
        child_item2 = next(c for c in children_resp2.json()["children"] if c["id"] == child_id)
        assert child_item2["bonus_today_min"] == 30

        quota_resp2 = client.get(f"/reports/quota-usage?child_id={child_id}", headers=headers)
        assert quota_resp2.json()["bonus_today_min"] == 30
        assert quota_resp2.json()["limit_min"] == base_limit + 30

        # Simulate day rollover: stale bonus from yesterday resets to 0 on read and next grant
        child_row = db_session.get(Child, child_id)
        child_row.bonus_date = (now - timedelta(days=1)).date()
        db_session.commit()

        children_next_day = client.get("/children", headers=headers)
        child_next_day = next(c for c in children_next_day.json()["children"] if c["id"] == child_id)
        assert child_next_day["bonus_today_min"] == 0

        quota_next_day = client.get(f"/reports/quota-usage?child_id={child_id}", headers=headers)
        assert quota_next_day.json()["bonus_today_min"] == 0
        assert quota_next_day.json()["limit_min"] == base_limit

    def test_command_wrong_child_id(self, client, db_session):
        """Command with wrong child_id returns 404."""
        headers, child_id = _create_test_setup(client, db_session, "wrongchildcmd@example.com")
        device = Device(id="wrong-child-cmd", child_id=child_id, name="Wrong Child Cmd", device_token_hash="hash")
        db_session.add(device)
        db_session.commit()

        response = client.post(f"/devices/{device.id}/commands", json={
            "child_id": "wrong-child-id",
            "command": "lock",
            "message": "Test"
        }, headers=headers)

        assert response.status_code == 404

    def test_command_invalid_command(self, client, db_session):
        """Invalid command returns 422."""
        headers, child_id = _create_test_setup(client, db_session, "invalidcmd@example.com")
        device = Device(id="invalid-cmd", child_id=child_id, name="Invalid Cmd", device_token_hash="hash")
        db_session.add(device)
        db_session.commit()

        response = client.post(f"/devices/{device.id}/commands", json={
            "child_id": child_id,
            "command": "invalid_command"
        }, headers=headers)

        assert response.status_code == 422


class TestDevicesOwnership:
    """Test ownership validation across all endpoints."""

    def test_manipulated_device_id_rejected(self, client, db_session):
        """Manipulated device_id in URL is rejected with 404."""
        headers_a, child_id_a = _create_test_setup(client, db_session, "parentAmanip@example.com")
        device_a = Device(id="dev-a-manip", child_id=child_id_a, name="Device A", device_token_hash="hash_a")
        db_session.add(device_a)
        db_session.commit()

        client_b = TestClient(client.app)
        headers_b, _ = _create_test_setup(client_b, db_session, "parentBmanip@example.com")

        for method in ["get", "patch", "delete"]:
            if method == "get":
                resp = client_b.get(f"/devices/{device_a.id}", headers=headers_b)
            elif method == "patch":
                resp = client_b.patch(f"/devices/{device_a.id}", json={"name": "Hacked"}, headers=headers_b)
            elif method == "delete":
                resp = client_b.delete(f"/devices/{device_a.id}", headers=headers_b)
            assert resp.status_code == 404
            assert "Device not found" in resp.json()["detail"]

        # Command endpoint
        resp = client_b.post(f"/devices/{device_a.id}/commands", json={
            "child_id": "wrong", "command": "lock", "message": "test"
        }, headers=headers_b)
        assert resp.status_code == 404

        # Status endpoint
        resp = client_b.get(f"/devices/{device_a.id}/status?child_id=wrong", headers=headers_b)
        assert resp.status_code == 404


class TestDevicesCSRF:
    """Test CSRF protection on mutating endpoints."""

    def test_update_without_csrf_fails(self, client, db_session):
        """PATCH without CSRF token fails."""
        headers, child_id = _create_test_setup(client, db_session, "csrfupd@example.com")
        device = Device(id="csrf-upd", child_id=child_id, name="CSRF Upd", device_token_hash="hash")
        db_session.add(device)
        db_session.commit()

        client.cookies.pop("ogk_csrf", None)
        headers_no_csrf = {"Origin": ALLOWED_ORIGIN}

        response = client.patch(f"/devices/{device.id}", json={"name": "No CSRF"}, headers=headers_no_csrf)
        assert response.status_code == 403

    def test_delete_without_csrf_fails(self, client, db_session):
        """DELETE without CSRF token fails."""
        headers, child_id = _create_test_setup(client, db_session, "csrfdel@example.com")
        device = Device(id="csrf-del", child_id=child_id, name="CSRF Del", device_token_hash="hash")
        db_session.add(device)
        db_session.commit()

        client.cookies.pop("ogk_csrf", None)
        headers_no_csrf = {"Origin": ALLOWED_ORIGIN}

        response = client.delete(f"/devices/{device.id}", headers=headers_no_csrf)
        assert response.status_code == 403

    def test_command_without_csrf_fails(self, client, db_session):
        """POST command without CSRF token fails."""
        headers, child_id = _create_test_setup(client, db_session, "csrfcmd@example.com")
        device = Device(id="csrf-cmd", child_id=child_id, name="CSRF Cmd", device_token_hash="hash")
        db_session.add(device)
        db_session.commit()

        client.cookies.pop("ogk_csrf", None)
        headers_no_csrf = {"Origin": ALLOWED_ORIGIN}

        response = client.post(f"/devices/{device.id}/commands", json={
            "child_id": child_id, "command": "lock", "message": "test"
        }, headers=headers_no_csrf)
        assert response.status_code == 403


# Note: Device creation is handled via pairing flow, not direct POST /devices
# So we don't test POST /devices here
