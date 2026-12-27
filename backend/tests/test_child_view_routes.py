"""Route-level authorization tests for the child-view role.

These tests drive the real HTTP routes. A child-view account must only read its
assigned child's data and must be rejected from every mutating parent route.
"""

import pytest
from fastapi.testclient import TestClient
from types import SimpleNamespace
from datetime import datetime, timezone

from backend.app.core.config import CSRF_COOKIE_NAME
from backend.app.main import app
from backend.app.models import (
    AccessRequest,
    Device,
    Event,
    Parent,
    Policy,
)
from backend.app.services.audit_log import create_audit_log

ALLOWED_ORIGIN = "http://localhost:5173"
PARENT_PASSWORD = "Password1234"
CHILD_VIEW_PASSWORD = "ChildView1234"


def _register(client, email, password=PARENT_PASSWORD, full_name="Parent"):
    response = client.post(
        "/auth/register",
        json={
            "full_name": full_name,
            "email": email,
            "password": password,
            "confirm_password": password,
            "consent_accepted": True,
        },
        headers={"Origin": ALLOWED_ORIGIN},
    )
    assert response.status_code == 201, response.text
    return response.json()["user"]["id"]


def _headers(client):
    return {
        "Origin": ALLOWED_ORIGIN,
        "X-CSRF-Token": client.cookies.get(CSRF_COOKIE_NAME, ""),
    }


def _login(client, email, password):
    response = client.post(
        "/auth/login",
        json={"email": email, "password": password},
        headers={"Origin": ALLOWED_ORIGIN},
    )
    assert response.status_code == 200, response.text
    return response.json()["user"]["id"]


def _create_child(client, headers, name):
    response = client.post("/children", json={"name": name, "age": 10}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _create_device(db_session, child_id, name):
    device = Device(
        id=f"dev-{name.lower().replace(' ', '-')}",
        child_id=child_id,
        name=name,
        device_token_hash=f"token-{name}",
    )
    db_session.add(device)
    db_session.commit()
    db_session.refresh(device)
    return device


class _AuditRequest:
    headers = {}
    client = SimpleNamespace(host="test")


def _audit_log(db_session, parent_id, child_id, target_id):
    log = create_audit_log(
        db_session,
        _AuditRequest(),
        parent_id,
        action="test_action",
        target_type="test",
        target_id=target_id,
        child_id=child_id,
    )
    db_session.commit()
    db_session.refresh(log)
    return log


def _policy_payload():
    return {
        "name": "Security Test Policy",
        "weekday_limit_min": 90,
        "weekend_limit_min": 150,
        "group_limits": {
            "study_unlimited": True,
            "study_min": 0,
            "games_min": 45,
            "entertainment_min": 45,
        },
        "schedule_matrix": [[1] * 48 for _ in range(7)],
        "app_rules": [],
        "blocked_web_categories": ["adult"],
        "blocked_domains": ["bad-example.com"],
        "allowed_domains": ["khanacademy.org"],
        "safe_search_enabled": True,
    }


@pytest.fixture
def world(client, db_session):
    _register(client, "parent-a@example.com")
    headers = _headers(client)
    parent_a = db_session.query(Parent).filter(Parent.email == "parent-a@example.com").one()

    child_a = _create_child(client, headers, "Child A")
    child_b = _create_child(client, headers, "Child B")
    device_a = _create_device(db_session, child_a, "Device A")
    device_b = _create_device(db_session, child_b, "Device B")

    policy_a = Policy(
        id="policy-a",
        child_id=child_a,
        name="Policy A",
        version=1,
        is_active=True,
        weekday_limit_min=60,
        weekend_limit_min=120,
    )
    policy_b = Policy(
        id="policy-b",
        child_id=child_b,
        name="Policy B",
        version=1,
        is_active=True,
        weekday_limit_min=60,
        weekend_limit_min=120,
    )
    db_session.add_all([policy_a, policy_b])
    db_session.commit()

    now = datetime.now(timezone.utc)
    event_a = Event(
        ts=now,
        device_id=device_a.id,
        child_id=child_a,
        type="app_start",
        subject="App A",
        duration_sec=120,
        policy_id=policy_a.id,
    )
    event_b = Event(
        ts=now,
        device_id=device_b.id,
        child_id=child_b,
        type="app_start",
        subject="App B",
        duration_sec=600,
        policy_id=policy_b.id,
    )
    db_session.add_all([event_a, event_b])
    db_session.commit()

    log_a = _audit_log(db_session, parent_a.id, child_a, "audit-target-a")
    log_b = _audit_log(db_session, parent_a.id, child_b, "audit-target-b")

    request_a = AccessRequest(
        id="req-a",
        child_id=child_a,
        device_id=device_a.id,
        request_type="extra_time",
        requested_value="15",
        reason="Need extra time",
        status="pending",
    )
    request_b = AccessRequest(
        id="req-b",
        child_id=child_b,
        device_id=device_b.id,
        request_type="false_positive",
        requested_value="example.com",
        reason="False positive",
        status="pending",
    )
    db_session.add_all([request_a, request_b])
    db_session.commit()

    client_b = TestClient(app)
    _register(client_b, "parent-b@example.com", full_name="Parent B")
    headers_b = _headers(client_b)
    parent_b = db_session.query(Parent).filter(Parent.email == "parent-b@example.com").one()
    child_c = _create_child(client_b, headers_b, "Child C")
    device_c = _create_device(db_session, child_c, "Device C")
    log_c = _audit_log(db_session, parent_b.id, child_c, "audit-target-c")
    db_session.commit()

    response = client.post(
        f"/children/{child_a}/child-view",
        json={
            "email": "child-view@example.com",
            "password": CHILD_VIEW_PASSWORD,
            "full_name": "Child View",
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text

    cv = TestClient(app)
    _login(cv, "child-view@example.com", CHILD_VIEW_PASSWORD)

    return {
        "parent_client": client,
        "parent_headers": headers,
        "cv": cv,
        "cv_headers": _headers(cv),
        "parent_a": parent_a,
        "parent_b": parent_b,
        "child_a": child_a,
        "child_b": child_b,
        "child_c": child_c,
        "device_a": device_a,
        "device_b": device_b,
        "device_c": device_c,
        "event_a": event_a,
        "event_b": event_b,
        "policy_a": policy_a,
        "policy_b": policy_b,
        "log_a": log_a,
        "log_b": log_b,
        "log_c": log_c,
        "request_a": request_a,
        "request_b": request_b,
    }


class TestChildViewAllowedReads:
    def test_children_list_returns_only_assigned_child(self, world):
        response = world["cv"].get("/children")
        assert response.status_code == 200
        ids = {child["id"] for child in response.json()["children"]}
        assert ids == {world["child_a"]}

    def test_child_get_own_and_cross_child_denied(self, world):
        own = world["cv"].get(f"/children/{world['child_a']}")
        assert own.status_code == 200
        assert own.json()["id"] == world["child_a"]

        assert world["cv"].get(f"/children/{world['child_b']}").status_code == 404
        assert world["cv"].get(f"/children/{world['child_c']}").status_code == 404

    def test_devices_list_returns_only_assigned_child_devices(self, world):
        response = world["cv"].get("/devices")
        assert response.status_code == 200
        ids = {device["id"] for device in response.json()["devices"]}
        assert ids == {world["device_a"].id}

    def test_device_get_own_and_cross_device_denied(self, world):
        own = world["cv"].get(f"/devices/{world['device_a'].id}")
        assert own.status_code == 200
        assert own.json()["id"] == world["device_a"].id

        assert world["cv"].get(f"/devices/{world['device_b'].id}").status_code == 404
        assert world["cv"].get(f"/devices/{world['device_c'].id}").status_code == 404

    def test_device_status_requires_matching_child(self, world):
        own = world["cv"].get(
            f"/devices/{world['device_a'].id}/status",
            params={"child_id": world["child_a"]},
        )
        assert own.status_code == 200

        mismatched = world["cv"].get(
            f"/devices/{world['device_a'].id}/status",
            params={"child_id": world["child_b"]},
        )
        assert mismatched.status_code == 404

        other_device = world["cv"].get(
            f"/devices/{world['device_b'].id}/status",
            params={"child_id": world["child_a"]},
        )
        assert other_device.status_code == 404

    def test_policies_list_own_and_cross_child_denied(self, world):
        own = world["cv"].get(f"/children/{world['child_a']}/policies")
        assert own.status_code == 200
        assert {p["id"] for p in own.json()["policies"]} == {world["policy_a"].id}

        assert world["cv"].get(f"/children/{world['child_b']}/policies").status_code == 404
        assert world["cv"].get(f"/children/{world['child_c']}/policies").status_code == 404

    def test_policy_detail_and_integrity_scope(self, world):
        own = world["cv"].get(f"/children/{world['child_a']}/policies/{world['policy_a'].id}")
        assert own.status_code == 200
        assert own.json()["id"] == world["policy_a"].id

        assert world["cv"].get(
            f"/children/{world['child_a']}/policies/{world['policy_b'].id}"
        ).status_code == 404

        active = world["cv"].get(f"/children/{world['child_a']}/policies/active")
        assert active.status_code == 200
        assert active.json()["policy"]["id"] == world["policy_a"].id

        integrity = world["cv"].get(
            f"/children/{world['child_a']}/policies/{world['policy_a'].id}/integrity"
        )
        assert integrity.status_code == 200

        assert world["cv"].get(
            f"/children/{world['child_b']}/policies/{world['policy_b'].id}/integrity"
        ).status_code == 404

    def test_reports_usage_daily_scoped_to_assigned_child(self, world):
        response = world["cv"].get("/reports/usage/daily", params={"child_id": world["child_a"]})
        assert response.status_code == 200
        data = response.json()
        assert data["child_id"] == world["child_a"]
        assert sum(row["duration_min"] for row in data["daily_usage"]) == pytest.approx(2.0)

        assert world["cv"].get(
            "/reports/usage/daily", params={"child_id": world["child_b"]}
        ).status_code == 404
        assert world["cv"].get(
            "/reports/usage/daily", params={"child_id": world["child_c"]}
        ).status_code == 404

    def test_reports_other_endpoints_scope(self, world):
        weekly = world["cv"].get("/reports/usage/weekly", params={"child_id": world["child_a"]})
        assert weekly.status_code == 200

        top_apps = world["cv"].get("/reports/top-apps", params={"child_id": world["child_a"]})
        assert top_apps.status_code == 200
        assert all(app["app"] != "App B" for app in top_apps.json()["top_apps"])

        top_domains = world["cv"].get("/reports/top-domains", params={"child_id": world["child_a"]})
        assert top_domains.status_code == 200

        blocked = world["cv"].get("/reports/blocked-count", params={"child_id": world["child_a"]})
        assert blocked.status_code == 200

        quota = world["cv"].get("/reports/quota-usage", params={"child_id": world["child_a"]})
        assert quota.status_code == 200

        activity = world["cv"].get("/reports/child-activity", params={"child_id": world["child_a"]})
        assert activity.status_code == 200
        assert activity.json()["child_id"] == world["child_a"]

        for endpoint in (
            "/reports/usage/weekly",
            "/reports/top-apps",
            "/reports/top-domains",
            "/reports/blocked-count",
            "/reports/quota-usage",
            "/reports/child-activity",
        ):
            response = world["cv"].get(endpoint, params={"child_id": world["child_b"]})
            assert response.status_code == 404, endpoint

    def test_reports_device_status_only_assigned_child(self, world):
        response = world["cv"].get("/reports/device-status")
        assert response.status_code == 200
        devices = response.json()["devices"]
        assert {device["id"] for device in devices} == {world["device_a"].id}

    def test_reports_audit_history_scoped(self, world):
        response = world["cv"].get("/reports/audit-history", params={"child_id": world["child_a"]})
        assert response.status_code == 200
        targets = {log["target_id"] for log in response.json()["logs"]}
        assert "audit-target-a" in targets
        assert "audit-target-b" not in targets
        assert "audit-target-c" not in targets

        assert world["cv"].get(
            "/reports/audit-history", params={"child_id": world["child_b"]}
        ).status_code == 404

    def test_audit_logs_list_and_detail_scoped(self, world):
        response = world["cv"].get("/audit-logs", params={"child_id": world["child_a"]})
        assert response.status_code == 200
        targets = {log["target_id"] for log in response.json()["logs"]}
        assert "audit-target-a" in targets
        assert "audit-target-b" not in targets
        assert "audit-target-c" not in targets

        assert world["cv"].get(
            "/audit-logs", params={"child_id": world["child_b"]}
        ).status_code == 404

        own_detail = world["cv"].get(f"/audit-logs/{world['log_a'].id}")
        assert own_detail.status_code == 200
        assert own_detail.json()["target_id"] == "audit-target-a"

        assert world["cv"].get(f"/audit-logs/{world['log_b'].id}").status_code == 404
        assert world["cv"].get(f"/audit-logs/{world['log_c'].id}").status_code == 404

    def test_events_list_and_detail_scoped(self, world):
        response = world["cv"].get("/events", params={"child_id": world["child_a"]})
        assert response.status_code == 200
        assert {event["subject"] for event in response.json()["events"]} == {"App A"}

        assert world["cv"].get("/events", params={"child_id": world["child_b"]}).status_code == 404

        own_detail = world["cv"].get(
            f"/events/{world['event_a'].id}", params={"child_id": world["child_a"]}
        )
        assert own_detail.status_code == 200

        assert world["cv"].get(
            f"/events/{world['event_a'].id}", params={"child_id": world["child_b"]}
        ).status_code == 404
        assert world["cv"].get(
            f"/events/{world['event_a'].id}", params={"child_id": world["child_c"]}
        ).status_code == 404

    def test_access_requests_scoped(self, world):
        response = world["cv"].get("/access-requests", params={"child_id": world["child_a"]})
        assert response.status_code == 200
        ids = {request["id"] for request in response.json()["requests"]}
        assert ids == {"req-a"}

        assert world["cv"].get(
            "/access-requests", params={"child_id": world["child_b"]}
        ).status_code == 404

        all_requests = world["cv"].get("/access-requests")
        assert all_requests.status_code == 200
        assert {request["id"] for request in all_requests.json()["requests"]} == {"req-a"}

    def test_unlock_requests_scoped(self, world):
        response = world["cv"].get("/reports/unlock-requests", params={"child_id": world["child_a"]})
        assert response.status_code == 200
        ids = {request["child_id"] for request in response.json()["requests"]}
        assert ids == {world["child_a"]}

        assert world["cv"].get(
            "/reports/unlock-requests", params={"child_id": world["child_b"]}
        ).status_code == 404

    def test_query_params_cannot_bypass_ownership(self, world):
        cv = world["cv"]
        assert cv.get(
            "/reports/usage/daily",
            params={"child_id": world["child_b"], "parent_id": world["child_a"]},
        ).status_code == 404
        assert cv.get(
            "/audit-logs",
            params={"child_id": world["child_b"], "parent_id": world["child_a"]},
        ).status_code == 404
        assert cv.get(
            "/events",
            params={"child_id": world["child_b"], "device_id": world["device_a"].id},
        ).status_code == 404
        assert cv.get(
            "/reports/device-status",
            params={"child_id": world["child_b"], "parent_id": world["child_a"]},
        ).status_code == 200
        devices = cv.get("/reports/device-status").json()["devices"]
        assert {device["id"] for device in devices} == {world["device_a"].id}

    def test_commands_list_scoped_to_assigned_device(self, world):
        response = world["cv"].get("/commands", params={"device_id": world["device_a"].id})
        assert response.status_code == 200

        assert world["cv"].get(
            "/commands", params={"device_id": world["device_b"].id}
        ).status_code == 404


class TestChildViewDeniedMutations:
    def test_all_parent_mutations_return_403(self, world):
        cv = world["cv"]
        child_a = world["child_a"]
        device_a = world["device_a"]
        policy_a = world["policy_a"]
        request_a = world["request_a"]

        cases = [
            ("POST", "/children", {}, {"json": {"name": "Hacked", "age": 8}}),
            ("PATCH", f"/children/{child_a}", {}, {"json": {"name": "Hacked"}}),
            ("DELETE", f"/children/{child_a}", {}, None),
            ("POST", f"/children/{child_a}/child-view", {}, {
                "json": {
                    "email": "hack@example.com",
                    "password": "Hacked1234",
                    "full_name": "Hacked",
                }
            }),
            ("POST", f"/children/{child_a}/policies", {}, {"json": _policy_payload()}),
            ("PATCH", f"/children/{child_a}/policies/{policy_a.id}", {}, {"json": {"name": "Hacked"}}),
            ("POST", f"/children/{child_a}/policies/{policy_a.id}/activate", {}, None),
            ("PATCH", f"/devices/{device_a.id}", {}, {"json": {"name": "Hacked"}}),
            ("POST", f"/devices/{device_a.id}/commands", {}, {
                "json": {"child_id": child_a, "command": "lock", "message": "hacked"}
            }),
            ("POST", f"/devices/{device_a.id}/legal-uninstall", {}, {"json": {"password": PARENT_PASSWORD}}),
            ("DELETE", f"/devices/{device_a.id}", {}, None),
            ("POST", "/pairing/generate", {}, {"json": {"child_id": child_a, "device_name": "Hacked"}}),
            ("POST", "/reports/retention/run", {}, None),
            ("DELETE", f"/reports/children/{child_a}/data", {}, None),
            ("PATCH", f"/access-requests/{request_a.id}", {"params": {"status": "approved"}}, None),
        ]

        for method, path, extra_kwargs, kwargs in cases:
            response = cv.request(method, path, headers=world["cv_headers"], **extra_kwargs, **(kwargs or {}))
            assert response.status_code == 403, (
                f"{method} {path} returned {response.status_code}: {response.text}"
            )


class TestParentRegression:
    def test_parent_can_read_own_resources(self, world):
        client = world["parent_client"]
        headers = world["parent_headers"]

        assert client.get(f"/children/{world['child_a']}").status_code == 200
        assert client.get(f"/children/{world['child_b']}").status_code == 200
        assert client.get(f"/devices/{world['device_a'].id}").status_code == 200
        assert client.get(f"/devices/{world['device_a'].id}/status",
                          params={"child_id": world["child_a"]}).status_code == 200
        assert client.get(f"/children/{world['child_a']}/policies").status_code == 200
        assert client.get("/reports/usage/daily",
                          params={"child_id": world["child_a"]}).status_code == 200
        assert client.get("/audit-logs",
                          params={"child_id": world["child_a"]}).status_code == 200
        assert client.get("/events",
                          params={"child_id": world["child_a"]}).status_code == 200

    def test_parent_can_mutate_own_resources(self, world):
        client = world["parent_client"]
        headers = world["parent_headers"]
        child_a = world["child_a"]
        device_a = world["device_a"]
        request_a = world["request_a"]

        updated = client.patch(
            f"/children/{child_a}",
            json={"name": "Child A Renamed"},
            headers=headers,
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["name"] == "Child A Renamed"

        policy = client.post(
            f"/children/{child_a}/policies",
            json=_policy_payload(),
            headers=headers,
        )
        assert policy.status_code == 201, policy.text
        policy_id = policy.json()["id"]

        patched_policy = client.patch(
            f"/children/{child_a}/policies/{policy_id}",
            json={"name": "Policy A Updated"},
            headers=headers,
        )
        assert patched_policy.status_code == 200, patched_policy.text

        activated = client.post(
            f"/children/{child_a}/policies/{policy_id}/activate",
            headers=headers,
        )
        assert activated.status_code == 200, activated.text

        device = client.patch(
            f"/devices/{device_a.id}",
            json={"name": "Device A Renamed"},
            headers=headers,
        )
        assert device.status_code == 200, device.text
        assert device.json()["name"] == "Device A Renamed"

        command = client.post(
            f"/devices/{device_a.id}/commands",
            json={"child_id": child_a, "command": "lock", "message": "test lock"},
            headers=headers,
        )
        assert command.status_code == 200, command.text

        resolved = client.patch(
            f"/access-requests/{request_a.id}",
            params={"status": "approved"},
            headers=headers,
        )
        assert resolved.status_code == 200, resolved.text

        new_child = client.post(
            "/children",
            json={"name": "Child D", "age": 9},
            headers=headers,
        )
        assert new_child.status_code == 201, new_child.text
        deleted = client.delete(f"/children/{new_child.json()['id']}", headers=headers)
        assert deleted.status_code == 204

    def test_parent_cannot_read_other_parent_child(self, world):
        client = world["parent_client"]
        assert client.get(f"/children/{world['child_c']}").status_code == 404
        assert client.get(f"/devices/{world['device_c'].id}").status_code == 404


class TestAnonymous:
    def test_anonymous_reads_rejected(self, client):
        anon = TestClient(app)
        assert anon.get("/children/test-child-1").status_code == 401
        assert anon.get("/devices/test-device-1").status_code == 401
        assert anon.get("/children/test-child-1/policies").status_code == 401
        assert anon.get("/reports/usage/daily", params={"child_id": "test-child-1"}).status_code == 401
        assert anon.get("/audit-logs").status_code == 401
        assert anon.get("/events", params={"child_id": "test-child-1"}).status_code == 401