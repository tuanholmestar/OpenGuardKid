"""Tests for Audit Log API endpoints."""

import pytest
from fastapi.testclient import TestClient
from datetime import datetime, timezone, timedelta

from backend.app.models import Parent, Child, Device, Policy, AuditLog
from backend.app.services.auth import hash_password, create_session
from backend.app.schemas.audit_log import AuditAction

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
    parent_id = child_resp.json()["parent_id"]
    return headers, child_id, parent_id


class TestAuditLogList:
    """Test GET /audit-logs endpoint."""

    def test_list_audit_logs_empty(self, client, db_session):
        """Parent with only registration audit log."""
        # Register but don't create child
        client.post("/auth/register", json={
            "full_name": "Test Parent",
            "email": "auditempty@example.com",
            "password": "TestPass123",
            "confirm_password": "TestPass123",
            "consent_accepted": True,
        }, headers={"Origin": ALLOWED_ORIGIN})
        headers = _auth_headers(client)

        response = client.get("/audit-logs", headers=headers)
        assert response.status_code == 200
        data = response.json()
        # Should have registration audit log
        assert data["total"] == 1
        log = data["logs"][0]
        assert log["action"] == "register"
        assert log["target_type"] == "parent"
        assert log["actor"] == "Phụ huynh (Test Parent)"

    def test_list_audit_logs_after_child_creation(self, client, db_session):
        """Audit logs are created when child is created."""
        headers, child_id, parent_id = _create_test_setup(client, db_session, "auditchild@example.com")

        response = client.get("/audit-logs", headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert data["total"] >= 1
        
        # Find the child_created log
        child_logs = [log for log in data["logs"] if log["action"] == "child_created"]
        assert len(child_logs) >= 1
        log = child_logs[0]
        assert log["parent_id"] == parent_id
        assert log["child_id"] == child_id
        assert log["action"] == "child_created"
        assert log["target_type"] == "child"
        assert log["target_id"] == child_id
        assert log["new_value"] is not None
        assert log["new_value"]["name"] == "Test Child"

    def test_list_audit_logs_with_filters(self, client, db_session):
        """Audit logs can be filtered by action, target_type, child_id, date range."""
        headers, child_id, parent_id = _create_test_setup(client, db_session, "auditfilter@example.com")

        # Create another child to generate more logs
        child_resp2 = client.post("/children", json={"name": "Child 2", "age": 8}, headers=headers)
        child_id2 = child_resp2.json()["id"]

        # Filter by action
        response = client.get("/audit-logs?action=child_created", headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert all(log["action"] == "child_created" for log in data["logs"])

        # Filter by child_id
        response = client.get(f"/audit-logs?child_id={child_id}", headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert all(log["child_id"] == child_id for log in data["logs"])

        # Filter by target_type
        response = client.get("/audit-logs?target_type=child", headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert all(log["target_type"] == "child" for log in data["logs"])

        # Filter by date range
        start_date = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')
        response = client.get(f"/audit-logs?start_date={start_date}", headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert data["total"] >= 1

    def test_list_audit_logs_pagination(self, client, db_session):
        """Audit logs support pagination."""
        headers, child_id, parent_id = _create_test_setup(client, db_session, "auditpage@example.com")

        # Create multiple children
        for i in range(5):
            client.post("/children", json={"name": f"Child {i}", "age": 5 + i}, headers=headers)

        response = client.get("/audit-logs?page=1&page_size=2", headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert len(data["logs"]) == 2
        assert data["page"] == 1
        assert data["page_size"] == 2
        assert data["total"] >= 6  # 1 initial + 5 new

        response = client.get("/audit-logs?page=2&page_size=2", headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert len(data["logs"]) == 2
        assert data["page"] == 2

    def test_list_audit_logs_unauthenticated(self, client, db_session):
        """Unauthenticated request returns 401."""
        headers, child_id, parent_id = _create_test_setup(client, db_session, "auditunauth@example.com")

        fresh_client = TestClient(client.app)
        response = fresh_client.get("/audit-logs", headers={"Origin": ALLOWED_ORIGIN})
        assert response.status_code == 401

    def test_list_audit_logs_other_parent(self, client, db_session):
        """Parent A cannot see Parent B's audit logs."""
        headers_a, child_id_a, parent_id_a = _create_test_setup(client, db_session, "parentAaudit@example.com")

        client_b = TestClient(client.app)
        headers_b, child_id_b, parent_id_b = _create_test_setup(client_b, db_session, "parentBaudit@example.com")

        # Parent A tries to access logs with Parent B's credentials won't work since different client
        # But we can verify Parent A only sees their own logs
        response_a = client.get("/audit-logs", headers=headers_a)
        assert response_a.status_code == 200
        data_a = response_a.json()
        assert all(log["parent_id"] == parent_id_a for log in data_a["logs"])


class TestAuditLogDetail:
    """Test GET /audit-logs/{log_id} endpoint."""

    def test_get_audit_log_detail(self, client, db_session):
        """Parent can get audit log detail by ID."""
        headers, child_id, parent_id = _create_test_setup(client, db_session, "auditdetail@example.com")

        response = client.get("/audit-logs", headers=headers)
        assert response.status_code == 200
        logs = response.json()["logs"]
        assert len(logs) >= 1
        
        log_id = logs[0]["id"]
        response = client.get(f"/audit-logs/{log_id}", headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert data["id"] == log_id
        assert data["action"] == "child_created"

    def test_get_audit_log_not_found(self, client, db_session):
        """Non-existent audit log returns 404."""
        headers, child_id, parent_id = _create_test_setup(client, db_session, "auditnotfound@example.com")

        response = client.get("/audit-logs/999999", headers=headers)
        assert response.status_code == 404
        assert "Audit log not found" in response.json()["detail"]

    def test_get_other_parent_audit_log(self, client, db_session):
        """Parent A cannot get Parent B's audit log detail."""
        headers_a, child_id_a, parent_id_a = _create_test_setup(client, db_session, "parentAauditd@example.com")

        client_b = TestClient(client.app)
        headers_b, child_id_b, parent_id_b = _create_test_setup(client_b, db_session, "parentBauditd@example.com")

        # Get a log ID from Parent B
        response_b = client_b.get("/audit-logs", headers=headers_b)
        log_id_b = response_b.json()["logs"][0]["id"]

        # Parent A tries to access Parent B's log
        response = client.get(f"/audit-logs/{log_id_b}", headers=headers_a)
        assert response.status_code == 404
        assert "Audit log not found" in response.json()["detail"]


class TestAuditLogContent:
    """Test audit log content and sanitization."""

    def test_audit_log_sanitizes_passwords(self, client, db_session):
        """Audit logs don't contain passwords."""
        headers, child_id, parent_id = _create_test_setup(client, db_session, "auditsanitize@example.com")

        response = client.get("/audit-logs", headers=headers)
        assert response.status_code == 200
        logs = response.json()["logs"]
        
        # Check that no log contains password fields
        for log in logs:
            if log["new_value"]:
                assert "password" not in str(log["new_value"]).lower()
                assert "token" not in str(log["new_value"]).lower()
            if log["old_value"]:
                assert "password" not in str(log["old_value"]).lower()
                assert "token" not in str(log["old_value"]).lower()

    def test_audit_log_child_update(self, client, db_session):
        """Audit log created when child is updated."""
        headers, child_id, parent_id = _create_test_setup(client, db_session, "auditupdate@example.com")

        # Update child
        client.patch(f"/children/{child_id}", json={"name": "Updated Name"}, headers=headers)

        response = client.get("/audit-logs?action=child_created", headers=headers)
        assert response.status_code == 200
        data = response.json()
        # Should have at least 2 logs: create and update
        assert data["total"] >= 2
        
        update_logs = [log for log in data["logs"] if log["new_value"] and log["new_value"].get("name") == "Updated Name"]
        assert len(update_logs) >= 1

    def test_audit_log_child_delete(self, client, db_session):
        """Audit log created when child is deleted."""
        headers, child_id, parent_id = _create_test_setup(client, db_session, "auditdelete@example.com")

        # Delete child
        client.delete(f"/children/{child_id}", headers=headers)

        response = client.get("/audit-logs", headers=headers)
        assert response.status_code == 200
        data = response.json()
        
        delete_logs = [log for log in data["logs"] if log["action"] == "child_deleted"]
        assert len(delete_logs) >= 1
        log = delete_logs[0]
        assert log["old_value"] is not None
        assert log["old_value"]["name"] == "Test Child"

    def test_audit_log_device_operations(self, client, db_session):
        """Audit logs created for device operations."""
        headers, child_id, parent_id = _create_test_setup(client, db_session, "auditdevice@example.com")

        # Generate pairing code
        gen_resp = client.post("/pairing/generate", json={
            "child_id": child_id,
            "device_name": "Test Device"
        }, headers=headers)
        raw_code = gen_resp.json()["code"]

        # Verify pairing (creates device)
        client.post("/pairing/verify", json={
            "child_id": child_id,
            "code": raw_code
        }, headers={"Origin": ALLOWED_ORIGIN})

        response = client.get("/audit-logs", headers=headers)
        assert response.status_code == 200
        data = response.json()
        
        # Check for pairing_generated and pairing_verified logs
        pairing_logs = [log for log in data["logs"] if log["action"] in ["pairing_generated", "pairing_verified"]]
        assert len(pairing_logs) >= 2

    def test_audit_log_policy_operations(self, client, db_session):
        """Audit logs created for policy operations."""
        headers, child_id, parent_id = _create_test_setup(client, db_session, "auditpolicy@example.com")

        # Create policy
        client.post(f"/children/{child_id}/policies", json={
            "name": "Test Policy",
            "weekday_limit_min": 90,
            "weekend_limit_min": 150,
            "group_limits": {
                "study_unlimited": True,
                "study_min": 0,
                "games_min": 60,
                "entertainment_min": 60
            },
            "schedule_matrix": [[1] * 48 for _ in range(7)],
        }, headers=headers)

        response = client.get("/audit-logs", headers=headers)
        assert response.status_code == 200
        data = response.json()
        
        policy_logs = [log for log in data["logs"] if log["action"] in ["policy_created", "policy_updated", "policy_activated"]]
        assert len(policy_logs) >= 1
        log = policy_logs[0]
        assert log["action"] == "policy_created"
        assert log["target_type"] == "policy"
        assert log["new_value"]["name"] == "Test Policy"

    def test_audit_log_device_command(self, client, db_session):
        """Audit log created when device command is sent."""
        headers, child_id, parent_id = _create_test_setup(client, db_session, "auditcmd@example.com")

        # Generate pairing code and verify
        gen_resp = client.post("/pairing/generate", json={
            "child_id": child_id,
            "device_name": "Test Device"
        }, headers=headers)
        raw_code = gen_resp.json()["code"]

        verify_resp = client.post("/pairing/verify", json={
            "child_id": child_id,
            "code": raw_code
        }, headers={"Origin": ALLOWED_ORIGIN})
        device_id = verify_resp.json()["device"]["id"]

        # Send lock command
        client.post(f"/devices/{device_id}/commands", json={
            "child_id": child_id,
            "command": "lock",
            "message": "Time's up!"
        }, headers=headers)

        response = client.get("/audit-logs", headers=headers)
        assert response.status_code == 200
        data = response.json()
        
        cmd_logs = [log for log in data["logs"] if log["action"] == "device_command"]
        assert len(cmd_logs) >= 1
        log = cmd_logs[0]
        assert log["target_type"] == "device"
        assert log["target_id"] == device_id
        assert log["new_value"]["is_locked"] is True
        assert log["new_value"]["lock_message"] == "Time's up!"


class TestAuditLogIPAddress:
    """Test IP address logging in audit logs."""

    def test_audit_log_contains_ip(self, client, db_session):
        """Audit logs contain IP address."""
        headers, child_id, parent_id = _create_test_setup(client, db_session, "auditip@example.com")

        response = client.get("/audit-logs", headers=headers)
        assert response.status_code == 200
        data = response.json()
        
        for log in data["logs"]:
            assert log["ip_address"] is not None
            assert log["ip_address"] != "unknown"


class TestAuditLogImmutability:
    """Test that audit logs cannot be modified or deleted."""

    def test_audit_log_cannot_be_deleted_via_api(self, client, db_session):
        """No DELETE endpoint for audit logs."""
        headers, child_id, parent_id = _create_test_setup(client, db_session, "auditimmu@example.com")

        response = client.get("/audit-logs", headers=headers)
        log_id = response.json()["logs"][0]["id"]

        # Try to delete (should 405 since no DELETE endpoint)
        response = client.delete(f"/audit-logs/{log_id}", headers=headers)
        assert response.status_code == 405

    def test_audit_log_cannot_be_modified_via_api(self, client, db_session):
        """No PATCH/PUT endpoint for audit logs."""
        headers, child_id, parent_id = _create_test_setup(client, db_session, "auditimmu2@example.com")

        response = client.get("/audit-logs", headers=headers)
        log_id = response.json()["logs"][0]["id"]

        # Try to modify (should 405 since no PATCH endpoint)
        response = client.patch(f"/audit-logs/{log_id}", json={"action": "hacked"}, headers=headers)
        assert response.status_code == 405

