"""Tests for Reports, Access Requests, and Data Retention endpoints."""

import pytest
from fastapi.testclient import TestClient
from datetime import datetime, timezone, timedelta
from unittest.mock import patch

from backend.app.models import Parent, Child, Device, Event, Policy, AccessRequest
from backend.app.services.auth import _hash_token

ALLOWED_ORIGIN = "http://localhost:5173"
REGISTER_EMAIL = "reports-parent@example.com"
REGISTER_PASSWORD = "ReportsPass123"


class _FixedDateTime(datetime):
    """datetime subclass with overridable now() for deterministic weekday/weekend tests."""

    _fixed_now = None

    @classmethod
    def now(cls, tz=None):
        return cls._fixed_now


def _register_and_login(client: TestClient) -> dict:
    client.post("/auth/register", json={
        "full_name": "Reports Parent",
        "email": REGISTER_EMAIL,
        "password": REGISTER_PASSWORD,
        "confirm_password": REGISTER_PASSWORD,
        "consent_accepted": True,
    }, headers={"Origin": ALLOWED_ORIGIN})
    client.post("/auth/login", json={
        "email": REGISTER_EMAIL,
        "password": REGISTER_PASSWORD,
    }, headers={"Origin": ALLOWED_ORIGIN})
    csrf = client.cookies.get("ogk_csrf", "")
    return {"Origin": ALLOWED_ORIGIN, "X-CSRF-Token": csrf}


def _setup(db_session, client):
    """Register parent via client, create child/device/policy in db_session linked to that parent."""
    headers = _register_and_login(client)
    parent = db_session.query(Parent).filter(Parent.email == REGISTER_EMAIL).first()
    child = Child(id="rep-child", parent_id=parent.id, name="Rep Child", age=8)
    db_session.add(child)
    db_session.commit()
    db_session.refresh(child)
    device = Device(id="rep-dev", child_id=child.id, name="Rep Device",
                    device_token_hash=_hash_token("rep-token"), is_active=True)
    db_session.add(device)
    policy = Policy(id="rep-pol", child_id=child.id, name="Rep Policy", version=1,
                    is_active=True, weekday_limit_min=60, weekend_limit_min=120)
    db_session.add(policy)
    db_session.commit()
    db_session.refresh(device)
    return headers, child, device, policy


class TestReports:
    def test_usage_daily(self, client, db_session):
        headers, child, device, policy = _setup(db_session, client)
        for i in range(3):
            db_session.add(Event(
                ts=datetime.now(timezone.utc), device_id=device.id, child_id=child.id,
                type="app_start", subject=f"App{i}", duration_sec=60 * (i + 1),
                policy_id=policy.id,
            ))
        db_session.commit()

        response = client.get(f"/reports/usage/daily?child_id={child.id}", headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert data["child_id"] == child.id
        assert len(data["daily_usage"]) >= 1

    def test_usage_weekly(self, client, db_session):
        headers, child, device, policy = _setup(db_session, client)
        db_session.add(Event(
            ts=datetime.now(timezone.utc), device_id=device.id, child_id=child.id,
            type="app_start", subject="App", duration_sec=120, policy_id=policy.id,
        ))
        db_session.commit()

        response = client.get(f"/reports/usage/weekly?child_id={child.id}", headers=headers)
        assert response.status_code == 200
        assert "weekly_usage" in response.json()

    def test_top_apps(self, client, db_session):
        headers, child, device, policy = _setup(db_session, client)
        for i in range(5):
            db_session.add(Event(
                ts=datetime.now(timezone.utc), device_id=device.id, child_id=child.id,
                type="app_start", subject=f"App{i % 3}", duration_sec=60, policy_id=policy.id,
            ))
        db_session.commit()

        response = client.get(f"/reports/top-apps?child_id={child.id}", headers=headers)
        assert response.status_code == 200
        assert len(response.json()["top_apps"]) <= 10

    def test_top_domains(self, client, db_session):
        headers, child, device, policy = _setup(db_session, client)
        db_session.add(Event(
            ts=datetime.now(timezone.utc), device_id=device.id, child_id=child.id,
            type="domain_query", subject="example.com", duration_sec=0, policy_id=policy.id,
        ))
        db_session.commit()

        response = client.get(f"/reports/top-domains?child_id={child.id}", headers=headers)
        assert response.status_code == 200
        assert any(d["domain"] == "example.com" for d in response.json()["top_domains"])

    def test_blocked_count(self, client, db_session):
        headers, child, device, policy = _setup(db_session, client)
        db_session.add(Event(
            ts=datetime.now(timezone.utc), device_id=device.id, child_id=child.id,
            type="blocked_app", subject="BadApp", duration_sec=0, policy_id=policy.id,
        ))
        db_session.commit()

        response = client.get(f"/reports/blocked-count?child_id={child.id}", headers=headers)
        assert response.status_code == 200
        assert response.json()["blocked_count"] >= 1

    def test_quota_usage(self, client, db_session):
        headers, child, device, policy = _setup(db_session, client)
        db_session.add(Event(
            ts=datetime.now(timezone.utc), device_id=device.id, child_id=child.id,
            type="app_start", subject="App", duration_sec=1200, policy_id=policy.id,
        ))
        db_session.commit()

        response = client.get(f"/reports/quota-usage?child_id={child.id}", headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert "used_today_min" in data
        assert "limit_min" in data

    def test_quota_usage_active_policy_weekday(self, client, db_session):
        headers, child, device, policy = _setup(db_session, client)
        db_session.add(Event(
            ts=datetime(2026, 12, 21, 12, 0, 0, tzinfo=timezone.utc),
            device_id=device.id, child_id=child.id,
            type="app_start", subject="App", duration_sec=1200, policy_id=policy.id,
        ))
        db_session.commit()

        _FixedDateTime._fixed_now = datetime(2026, 12, 21, 10, 0, 0, tzinfo=timezone.utc)
        try:
            with patch('backend.app.api.reports.datetime', _FixedDateTime):
                response = client.get(f"/reports/quota-usage?child_id={child.id}", headers=headers)
        finally:
            _FixedDateTime._fixed_now = None
        assert response.status_code == 200
        data = response.json()
        assert data["limit_min"] == policy.weekday_limit_min
        assert data["policy_version"] == policy.version

    def test_quota_usage_no_policy_weekday(self, client, db_session):
        headers = _register_and_login(client)
        parent = db_session.query(Parent).filter(Parent.email == REGISTER_EMAIL).first()
        child = Child(id="quota-np-child", parent_id=parent.id, name="Quota No Policy Child", age=8)
        db_session.add(child)
        device = Device(id="quota-np-dev", child_id=child.id, name="Quota NP Device",
                        device_token_hash=_hash_token("quota-np-token"), is_active=True)
        db_session.add(device)
        db_session.commit()
        db_session.refresh(child)
        db_session.refresh(device)

        # Tạo policy không active để thỏa mãn FK trên events.policy_id,
        # nhưng quota_usage query is_active=True nên policy vẫn là None.
        dummy_policy = Policy(
            id="quota-np-dummy-pol", child_id=child.id, name="Dummy",
            version=1, is_active=False,
            weekday_limit_min=90, weekend_limit_min=150,
        )
        db_session.add(dummy_policy)

        db_session.add(Event(
            ts=datetime(2026, 12, 21, 12, 0, 0, tzinfo=timezone.utc),
            device_id=device.id, child_id=child.id,
            type="app_start", subject="App", duration_sec=1200,
            policy_id="quota-np-dummy-pol",
        ))
        db_session.commit()

        _FixedDateTime._fixed_now = datetime(2026, 12, 21, 10, 0, 0, tzinfo=timezone.utc)
        try:
            with patch('backend.app.api.reports.datetime', _FixedDateTime):
                response = client.get(f"/reports/quota-usage?child_id={child.id}", headers=headers)
        finally:
            _FixedDateTime._fixed_now = None
        assert response.status_code == 200
        data = response.json()
        assert data["limit_min"] == 0
        assert data["policy_version"] == 0

    def test_quota_usage_no_policy_weekend(self, client, db_session):
        headers = _register_and_login(client)
        parent = db_session.query(Parent).filter(Parent.email == REGISTER_EMAIL).first()
        child = Child(id="quota-np-weekend-child", parent_id=parent.id, name="Quota Weekend Child", age=8)
        db_session.add(child)
        device = Device(id="quota-np-weekend-dev", child_id=child.id, name="Quota Weekend Device",
                        device_token_hash=_hash_token("quota-np-weekend-token"), is_active=True)
        db_session.add(device)
        db_session.commit()
        db_session.refresh(child)
        db_session.refresh(device)

        dummy_policy = Policy(
            id="quota-np-weekend-dummy-pol", child_id=child.id, name="Dummy",
            version=1, is_active=False,
            weekday_limit_min=90, weekend_limit_min=150,
        )
        db_session.add(dummy_policy)

        db_session.add(Event(
            ts=datetime(2026, 12, 26, 12, 0, 0, tzinfo=timezone.utc),
            device_id=device.id, child_id=child.id,
            type="app_start", subject="App", duration_sec=1200,
            policy_id="quota-np-weekend-dummy-pol",
        ))
        db_session.commit()

        _FixedDateTime._fixed_now = datetime(2026, 12, 26, 10, 0, 0, tzinfo=timezone.utc)
        try:
            with patch('backend.app.api.reports.datetime', _FixedDateTime):
                response = client.get(f"/reports/quota-usage?child_id={child.id}", headers=headers)
        finally:
            _FixedDateTime._fixed_now = None
        assert response.status_code == 200
        data = response.json()
        assert data["limit_min"] == 0
        assert data["policy_version"] == 0

    def test_child_activity(self, client, db_session):
        headers, child, device, policy = _setup(db_session, client)

        response = client.get(f"/reports/child-activity?child_id={child.id}", headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert data["child_id"] == child.id
        assert "total_events" in data

    def test_device_status(self, client, db_session):
        headers, child, device, policy = _setup(db_session, client)

        response = client.get("/reports/device-status", headers=headers)
        assert response.status_code == 200
        assert any(d["id"] == device.id for d in response.json()["devices"])

    def test_audit_history(self, client, db_session):
        headers, child, device, policy = _setup(db_session, client)

        response = client.get("/reports/audit-history", headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert "logs" in data
        assert "total" in data

    def test_reports_other_parent_404(self, client, db_session):
        headers = _register_and_login(client)
        response = client.get("/reports/usage/daily?child_id=nonexistent-child", headers=headers)
        assert response.status_code == 404


class TestAccessRequests:
    def test_create_access_request(self, client, db_session):
        headers, child, device, policy = _setup(db_session, client)

        response = client.post("/access-requests", params={
            "child_id": child.id, "device_id": device.id,
            "request_type": "extra_time", "requested_value": "30",
            "reason": "Need more time for homework",
        }, headers={"Authorization": "Bearer rep-token"})
        assert response.status_code == 201
        data = response.json()
        assert data["status"] == "pending"
        assert data["request_type"] == "extra_time"
        # Persisted device_id must equal the authenticated device id.
        ar = db_session.query(AccessRequest).filter(AccessRequest.child_id == child.id).first()
        assert ar is not None
        assert ar.device_id == device.id

    def test_create_access_request_mismatched_device_id(self, client, db_session):
        headers, child, device, policy = _setup(db_session, client)

        response = client.post("/access-requests", params={
            "child_id": child.id, "device_id": "nonexistent-device",
            "request_type": "extra_time", "requested_value": "30", "reason": "x",
        }, headers={"Authorization": "Bearer rep-token"})
        assert response.status_code == 403
        # No AccessRequest must be persisted after rejection.
        assert db_session.query(AccessRequest).filter(
            AccessRequest.child_id == child.id
        ).count() == 0

    def test_create_access_request_another_child(self, client, db_session):
        headers, child, device, policy = _setup(db_session, client)
        # A second child owned by the same parent, different device.
        other_child = Child(id="rep-child-2", parent_id=child.parent_id, name="Rep Child 2", age=6)
        db_session.add(other_child)
        db_session.commit()

        response = client.post("/access-requests", params={
            "child_id": other_child.id, "device_id": device.id,
            "request_type": "extra_time", "requested_value": "30", "reason": "x",
        }, headers={"Authorization": "Bearer rep-token"})
        # The authenticated device does not belong to the other child.
        assert response.status_code == 403
        assert db_session.query(AccessRequest).count() == 0

    def test_create_access_request_revoked_device(self, client, db_session):
        headers, child, device, policy = _setup(db_session, client)
        revoked = Device(id="rep-revoked", child_id=child.id, name="Revoked",
                         device_token_hash=_hash_token("revoked-token"), is_active=False)
        db_session.add(revoked)
        db_session.commit()

        response = client.post("/access-requests", params={
            "child_id": child.id, "device_id": revoked.id,
            "request_type": "extra_time", "requested_value": "30", "reason": "x",
        }, headers={"Authorization": "Bearer revoked-token"})
        assert response.status_code == 401
        assert db_session.query(AccessRequest).count() == 0

    def test_create_access_request_wrong_device_child(self, client, db_session):
        headers, child, device, policy = _setup(db_session, client)

        response = client.post("/access-requests", params={
            "child_id": "other-child", "device_id": device.id,
            "request_type": "extra_time", "requested_value": "30", "reason": "x",
        }, headers={"Authorization": "Bearer rep-token"})
        assert response.status_code == 403

    def test_list_access_requests(self, client, db_session):
        headers, child, device, policy = _setup(db_session, client)
        db_session.add(AccessRequest(id="ar-1", child_id=child.id, device_id=device.id,
                                     request_type="extra_time", requested_value="30",
                                     reason="x", status="pending"))
        db_session.commit()

        response = client.get("/access-requests", headers=headers)
        assert response.status_code == 200
        assert response.json()["total"] >= 1

    def test_resolve_access_request(self, client, db_session):
        headers, child, device, policy = _setup(db_session, client)
        ar = AccessRequest(id="ar-2", child_id=child.id, device_id=device.id,
                           request_type="extra_time", requested_value="30", reason="x",
                           status="pending")
        db_session.add(ar)
        db_session.commit()

        response = client.patch("/access-requests/ar-2", params={
            "status": "approved", "parent_reply": "Granted",
        }, headers=headers)
        assert response.status_code == 200
        assert response.json()["status"] == "approved"

    def test_resolve_access_request_other_parent_404(self, client, db_session):
        headers, child, device, policy = _setup(db_session, client)
        ar = AccessRequest(id="ar-3", child_id=child.id, device_id=device.id,
                           request_type="extra_time", requested_value="30", reason="x",
                           status="pending")
        db_session.add(ar)
        db_session.commit()

        # Log out parent1 so we can authenticate as a different parent
        client.post("/auth/logout", headers=headers)

        client.post("/auth/register", json={
            "full_name": "Other3", "email": "other3@example.com",
            "password": "OtherPass123", "confirm_password": "OtherPass123",
            "consent_accepted": True,
        }, headers={"Origin": ALLOWED_ORIGIN})
        csrf = client.cookies.get("ogk_csrf", "")
        other_headers = {"Origin": ALLOWED_ORIGIN, "X-CSRF-Token": csrf}

        response = client.patch("/access-requests/ar-3", params={"status": "approved"},
                                headers=other_headers)
        assert response.status_code == 404


class TestRetention:
    def test_run_retention_deletes_old_events(self, client, db_session):
        headers, child, device, policy = _setup(db_session, client)
        old_ts = datetime.now(timezone.utc) - timedelta(days=100)
        db_session.add(Event(
            ts=old_ts, device_id=device.id, child_id=child.id,
            type="app_start", subject="OldApp", duration_sec=10, policy_id=policy.id,
        ))
        db_session.add(Event(
            ts=datetime.now(timezone.utc), device_id=device.id, child_id=child.id,
            type="app_start", subject="NewApp", duration_sec=10, policy_id=policy.id,
        ))
        db_session.commit()

        response = client.post("/reports/retention/run?retention_days=90", headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert data["deleted_events"] >= 1

        # New events are stored encrypted; verify retention via the blind index,
        # not the plaintext subject column (which is NULL for encrypted rows).
        from backend.app.services.event_subject_crypto import subject_blind_index

        old_blind = subject_blind_index("OldApp")
        new_blind = subject_blind_index("NewApp")
        old_still = db_session.query(Event).filter(Event.subject_blind_index == old_blind).first()
        new_still = db_session.query(Event).filter(Event.subject_blind_index == new_blind).first()
        assert old_still is None
        assert new_still is not None


class TestDeviceAccessRequestStatus:
    """Agent (device Bearer) can read only its own request statuses."""

    def _second_device(self, db_session, child, token="dev2-token"):
        device2 = Device(id="rep-dev2", child_id=child.id, name="Rep Device 2",
                         device_token_hash=_hash_token(token), is_active=True)
        db_session.add(device2)
        db_session.commit()
        return device2

    def test_returns_only_own_requests(self, client, db_session):
        headers, child, device, policy = _setup(db_session, client)
        device2 = self._second_device(db_session, child)
        db_session.add_all([
            AccessRequest(id="ar-own", child_id=child.id, device_id=device.id,
                         request_type="extra_time", requested_value="15", reason="x",
                         status="pending"),
            AccessRequest(id="ar-other", child_id=child.id, device_id=device2.id,
                         request_type="false_positive", requested_value="evil.com", reason="y",
                         status="approved"),
        ])
        db_session.commit()

        response = client.get("/access-requests/device/status",
                              headers={"Authorization": "Bearer rep-token"})
        assert response.status_code == 200
        ids = {r["id"] for r in response.json()["requests"]}
        assert "ar-own" in ids
        assert "ar-other" not in ids  # other device's request not leaked

    def test_requires_bearer_and_rejects_revoked(self, client, db_session):
        headers, child, device, policy = _setup(db_session, client)
        # No token
        assert client.get("/access-requests/device/status").status_code == 401
        # Invalid token
        assert client.get("/access-requests/device/status",
                          headers={"Authorization": "Bearer nope"}).status_code == 401
        # Revoked device
        revoked = Device(id="rep-revoked2", child_id=child.id, name="Revoked",
                         device_token_hash=_hash_token("revoked-token2"), is_active=False)
        db_session.add(revoked)
        db_session.commit()
        assert client.get("/access-requests/device/status",
                          headers={"Authorization": "Bearer revoked-token2"}).status_code == 401

    def test_reflects_pending_approved_rejected_with_reply(self, client, db_session):
        headers, child, device, policy = _setup(db_session, client)
        now = datetime.now(timezone.utc)
        db_session.add_all([
            AccessRequest(id="ar-p", child_id=child.id, device_id=device.id,
                         request_type="extra_time", requested_value="15", reason="x",
                         status="pending"),
            AccessRequest(id="ar-a", child_id=child.id, device_id=device.id,
                         request_type="extra_time", requested_value="15", reason="x",
                         status="approved", parent_reply="Được", resolved_at=now),
            AccessRequest(id="ar-r", child_id=child.id, device_id=device.id,
                         request_type="false_positive", requested_value="bad.com", reason="y",
                         status="rejected", parent_reply="Không", resolved_at=now),
        ])
        db_session.commit()

        response = client.get("/access-requests/device/status",
                              headers={"Authorization": "Bearer rep-token"})
        assert response.status_code == 200
        by_id = {r["id"]: r for r in response.json()["requests"]}
        assert set(by_id) == {"ar-p", "ar-a", "ar-r"}
        assert by_id["ar-p"]["status"] == "pending"
        assert by_id["ar-a"]["status"] == "approved"
        assert by_id["ar-a"]["parent_reply"] == "Được"
        assert by_id["ar-a"]["resolved_at"] is not None
        assert by_id["ar-r"]["status"] == "rejected"
        assert by_id["ar-r"]["parent_reply"] == "Không"

    def test_empty_when_no_requests(self, client, db_session):
        headers, child, device, policy = _setup(db_session, client)
        response = client.get("/access-requests/device/status",
                              headers={"Authorization": "Bearer rep-token"})
        assert response.status_code == 200
        assert response.json()["requests"] == []


class TestChildDataDeletion:
    """Tests for DELETE /reports/children/{child_id}/data."""

    def test_delete_child_data_deletes_only_target_child_events_and_logs_audit(self, client, db_session):
        headers, child1, device1, policy1 = _setup(db_session, client)

        # Create a sibling child under the same parent with its own device, policy, and events
        child2 = Child(id="rep-child-sibling", parent_id=child1.parent_id, name="Sibling Child", age=11)
        device2 = Device(
            id="rep-dev-sibling",
            child_id=child2.id,
            name="Sibling Device",
            device_token_hash=_hash_token("sibling-token"),
            is_active=True,
        )
        policy2 = Policy(
            id="rep-pol-sibling",
            child_id=child2.id,
            name="Sibling Policy",
            version=1,
            is_active=True,
            weekday_limit_min=90,
            weekend_limit_min=150,
        )
        db_session.add_all([child2, device2, policy2])
        db_session.commit()

        base_ts = datetime(2026, 12, 20, 10, 0, 0, tzinfo=timezone.utc)
        for i in range(3):
            db_session.add(
                Event(
                    ts=base_ts + timedelta(minutes=i),
                    device_id=device1.id,
                    child_id=child1.id,
                    type="app_start",
                    subject=f"Child1App{i}",
                    duration_sec=120,
                    policy_id=policy1.id,
                )
            )
        for j in range(2):
            db_session.add(
                Event(
                    ts=base_ts + timedelta(minutes=10 + j),
                    device_id=device2.id,
                    child_id=child2.id,
                    type="domain_query",
                    subject=f"sibling{j}.edu.vn",
                    duration_sec=0,
                    policy_id=policy2.id,
                )
            )
        db_session.commit()

        resp = client.delete(f"/reports/children/{child1.id}/data", headers=headers)
        assert resp.status_code == 200
        assert resp.json() == {
            "deleted_events": 3,
            "child_id": child1.id,
        }

        # Target child events are deleted; sibling child events remain intact
        assert db_session.query(Event).filter(Event.child_id == child1.id).count() == 0
        assert db_session.query(Event).filter(Event.child_id == child2.id).count() == 2

        db_session.refresh(device1)
        assert device1.pending_data_wipe_at is not None
        db_session.refresh(device2)
        assert device2.pending_data_wipe_at is None

        # Child profile itself still exists
        assert db_session.get(Child, child1.id) is not None

        # AuditLog entry recorded with action="delete_child_data"
        audit_resp = client.get("/audit-logs?action=delete_child_data", headers=headers)
        assert audit_resp.status_code == 200
        logs = audit_resp.json()["logs"]
        assert len(logs) == 1
        assert logs[0]["action"] == "delete_child_data"
        assert logs[0]["target_type"] == "child"
        assert logs[0]["target_id"] == child1.id
        assert logs[0]["child_id"] == child1.id
        assert logs[0]["new_value"]["deleted_events"] == 3

    def test_delete_child_data_requires_csrf(self, client, db_session):
        headers, child, device, policy = _setup(db_session, client)
        db_session.add(
            Event(
                ts=datetime.now(timezone.utc),
                device_id=device.id,
                child_id=child.id,
                type="app_start",
                subject="KeepApp",
                duration_sec=60,
                policy_id=policy.id,
            )
        )
        db_session.commit()

        # Omit X-CSRF-Token header
        resp = client.delete(
            f"/reports/children/{child.id}/data",
            headers={"Origin": ALLOWED_ORIGIN},
        )
        assert resp.status_code == 403
        assert db_session.query(Event).filter(Event.child_id == child.id).count() == 1

    def test_delete_child_data_blocks_cross_parent_idor_with_404(self, client, db_session):
        headers_a, child_a, device_a, policy_a = _setup(db_session, client)
        db_session.add(
            Event(
                ts=datetime.now(timezone.utc),
                device_id=device_a.id,
                child_id=child_a.id,
                type="app_start",
                subject="ParentAApp",
                duration_sec=60,
                policy_id=policy_a.id,
            )
        )
        db_session.commit()

        # Register and authenticate as Parent B on an isolated TestClient
        client_b = TestClient(client.app)
        client_b.post(
            "/auth/register",
            json={
                "full_name": "Other Parent B",
                "email": "parent-b-idor@example.com",
                "password": "OtherParentPass123",
                "confirm_password": "OtherParentPass123",
                "consent_accepted": True,
            },
            headers={"Origin": ALLOWED_ORIGIN},
        )
        csrf_b = client_b.cookies.get("ogk_csrf", "")
        headers_b = {"Origin": ALLOWED_ORIGIN, "X-CSRF-Token": csrf_b}

        resp = client_b.delete(f"/reports/children/{child_a.id}/data", headers=headers_b)
        assert resp.status_code == 404
        assert "Child not found" in resp.json()["detail"]

        # Parent A's child events must NOT be deleted
        assert db_session.query(Event).filter(Event.child_id == child_a.id).count() == 1
