"""Dedicated negative security test suite for OpenGuard Kids Backend.

Covers:
1. Cross-parent IDOR across children, devices, policies, commands, events,
   reports, retention, access requests, pairing, and audit logs (must return 404
   or strict tenant-filtered 200 — never leak or mutate foreign data).
2. Cross-device / cross-child Agent Bearer token isolation.
3. CSRF missing / mismatch & disallowed Origin / Referer -> 403 across all
   mutating Parent endpoints.
4. Reused, expired, and brute-force-exhausted pairing codes -> 422 / 410.
5. Login rate limit / account lockout -> 429 (even with valid password while locked).
6. CSV formula injection sanitizer (`=`, `+`, `-`, `@`, tab, CR/LF) & JSON-only
   Content-Type verification on `/reports/*`.
7. Idempotent `backend/scripts/seed_demo.py` verification.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from backend.app.api.auth import (
    require_csrf,
    require_csrf_allow_child_view,
    require_csrf_or_origin,
)
from backend.app.api.reports import sanitize_csv_cell
from backend.app.core.config import PAIRING_CODE_MAX_ATTEMPTS
from backend.app.main import app as backend_app
from backend.app.models import (
    AccessRequest,
    AuditLog,
    Child,
    Command,
    Device,
    Event,
    PairingCode,
    Parent,
    Policy,
)
from backend.app.services.auth import _hash_token
from backend.scripts.seed_demo import (
    DEMO_CHILD_ID,
    DEMO_CHILD_NAME,
    DEMO_PARENT_EMAIL,
    DEMO_PARENT_PASSWORD,
    check_alembic_stamp_needed,
    ensure_demo_ed25519_keys,
    main as seed_demo_main,
    parse_env_file,
    seed_demo_database,
    verify_ed25519_keypair_b64,
)

ALLOWED_ORIGIN = "http://localhost:5173"


def _register_parent_client(app, email: str, full_name: str, password: str = "StrongPass123!"):
    """Create an isolated TestClient, register a parent, and return (client, csrf_headers)."""
    c = TestClient(app)
    resp = c.post(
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
    assert resp.status_code == 201, resp.text
    csrf = c.cookies.get("ogk_csrf", "")
    headers = {"Origin": ALLOWED_ORIGIN, "X-CSRF-Token": csrf}
    return c, headers, resp.json()["user"]["id"]


def _valid_policy_payload(name: str = "Security Test Policy") -> dict:
    return {
        "name": name,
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
def two_tenant_world(client, db_session):
    """Provision two complete, isolated parent tenants (Tenant A and Tenant B)."""
    now = datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone.utc)

    client_a, headers_a, parent_a_id = _register_parent_client(
        client.app, "sec-parent-a@example.com", "Parent Alpha"
    )
    client_b, headers_b, parent_b_id = _register_parent_client(
        client.app, "sec-parent-b@example.com", "Parent Bravo"
    )

    child_a = Child(
        id="sec-child-a",
        parent_id=parent_a_id,
        name="Child Alpha",
        age=10,
        created_at=now - timedelta(minutes=10),
        updated_at=now - timedelta(minutes=10),
    )
    child_b = Child(
        id="sec-child-b",
        parent_id=parent_b_id,
        name="Child Bravo",
        age=11,
        created_at=now - timedelta(minutes=5),
        updated_at=now - timedelta(minutes=5),
    )
    db_session.add_all([child_a, child_b])
    db_session.flush()

    token_a = "device-token-alpha-secret-123456"
    token_b = "device-token-bravo-secret-654321"
    device_a = Device(
        id="sec-device-a",
        child_id=child_a.id,
        name="Alpha Laptop",
        device_token_hash=_hash_token(token_a),
        is_active=True,
        created_at=now - timedelta(minutes=9),
    )
    device_b = Device(
        id="sec-device-b",
        child_id=child_b.id,
        name="Bravo Desktop",
        device_token_hash=_hash_token(token_b),
        is_active=True,
        created_at=now - timedelta(minutes=4),
    )
    db_session.add_all([device_a, device_b])
    db_session.flush()

    policy_a = Policy(
        id="sec-policy-a",
        child_id=child_a.id,
        name="Alpha Active Policy",
        version=1,
        is_active=True,
        weekday_limit_min=90,
        weekend_limit_min=150,
        group_limits_json={
            "study_unlimited": True,
            "study_min": 0,
            "games_min": 60,
            "entertainment_min": 60,
        },
        schedule_matrix_json=[[1] * 48 for _ in range(7)],
        app_rules_json=[],
        blocked_web_categories_json=["adult"],
        blocked_domains_json=["blocked-alpha.com"],
        allowed_domains_json=["vio.edu.vn"],
        safe_search_enabled=True,
        created_by_parent_id=parent_a_id,
        created_at=now - timedelta(minutes=8),
    )
    policy_b = Policy(
        id="sec-policy-b",
        child_id=child_b.id,
        name="Bravo Active Policy",
        version=1,
        is_active=True,
        weekday_limit_min=60,
        weekend_limit_min=120,
        group_limits_json={
            "study_unlimited": True,
            "study_min": 0,
            "games_min": 30,
            "entertainment_min": 30,
        },
        schedule_matrix_json=[[1] * 48 for _ in range(7)],
        app_rules_json=[],
        blocked_web_categories_json=["gambling"],
        blocked_domains_json=["blocked-bravo.com"],
        allowed_domains_json=[],
        safe_search_enabled=True,
        created_by_parent_id=parent_b_id,
        created_at=now - timedelta(minutes=3),
    )
    db_session.add_all([policy_a, policy_b])
    db_session.flush()

    cmd_a = Command(
        id="sec-cmd-a",
        device_id=device_a.id,
        command_type="lock",
        status="pending",
        parameters_json={"message": "Alpha lock"},
        issued_by=parent_a_id,
        created_at=now - timedelta(minutes=7),
    )
    event_a_recent = Event(
        ts=now - timedelta(hours=1),
        device_id=device_a.id,
        child_id=child_a.id,
        type="app_start",
        subject="chrome.exe",
        duration_sec=300,
        policy_id=policy_a.id,
    )
    event_a_old = Event(
        ts=datetime.now(timezone.utc) - timedelta(days=120),
        device_id=device_a.id,
        child_id=child_a.id,
        type="blocked_domain",
        subject="blocked-demo.example",
        duration_sec=0,
        policy_id=policy_a.id,
    )
    event_b_old = Event(
        ts=datetime.now(timezone.utc) - timedelta(days=120),
        device_id=device_b.id,
        child_id=child_b.id,
        type="app_start",
        subject="notepad.exe",
        duration_sec=60,
        policy_id=policy_b.id,
    )
    req_a = AccessRequest(
        id="sec-req-a",
        child_id=child_a.id,
        device_id=device_a.id,
        request_type="extra_time",
        requested_value="15",
        reason="Alpha homework",
        status="pending",
        created_at=now - timedelta(minutes=6),
    )
    db_session.add_all([cmd_a, event_a_recent, event_a_old, event_b_old, req_a])
    db_session.commit()
    db_session.refresh(event_a_recent)
    db_session.refresh(event_a_old)
    db_session.refresh(event_b_old)

    log_a = (
        db_session.query(AuditLog)
        .filter(AuditLog.parent_id == parent_a_id)
        .order_by(AuditLog.id.asc())
        .first()
    )

    yield {
        "client_a": client_a,
        "headers_a": headers_a,
        "parent_a_id": parent_a_id,
        "child_a": child_a,
        "device_a": device_a,
        "token_a": token_a,
        "policy_a": policy_a,
        "cmd_a": cmd_a,
        "event_a_recent": event_a_recent,
        "event_a_old": event_a_old,
        "req_a": req_a,
        "log_a": log_a,
        "client_b": client_b,
        "headers_b": headers_b,
        "parent_b_id": parent_b_id,
        "child_b": child_b,
        "device_b": device_b,
        "token_b": token_b,
        "policy_b": policy_b,
        "event_b_old": event_b_old,
    }

    client_a.close()
    client_b.close()


class TestCrossParentIDOR:
    """Parent B must receive 404 (no enumeration) on all Parent A resources."""

    def test_idor_children_crud_returns_404(self, two_tenant_world, db_session):
        w = two_tenant_world
        cb, hb = w["client_b"], w["headers_b"]
        ca_id = w["child_a"].id

        assert cb.get(f"/children/{ca_id}", headers=hb).status_code == 404
        assert cb.patch(f"/children/{ca_id}", json={"name": "Pwned"}, headers=hb).status_code == 404
        assert cb.delete(f"/children/{ca_id}", headers=hb).status_code == 404

        db_session.refresh(w["child_a"])
        assert w["child_a"].name == "Child Alpha"

    def test_idor_devices_and_commands_returns_404(self, two_tenant_world, db_session):
        w = two_tenant_world
        cb, hb = w["client_b"], w["headers_b"]
        da_id = w["device_a"].id
        ca_id = w["child_a"].id

        assert cb.get(f"/devices/{da_id}", headers=hb).status_code == 404
        assert cb.get(f"/devices/{da_id}/status?child_id={ca_id}", headers=hb).status_code == 404
        assert cb.patch(f"/devices/{da_id}", json={"name": "Pwned"}, headers=hb).status_code == 404
        assert cb.delete(f"/devices/{da_id}", headers=hb).status_code == 404

        # Even supplying Parent A's real child_id in command body must return 404
        cmd_resp = cb.post(
            f"/devices/{da_id}/commands",
            json={"child_id": ca_id, "command": "lock", "message": "Hostile lock"},
            headers=hb,
        )
        assert cmd_resp.status_code == 404
        db_session.refresh(w["device_a"])
        assert w["device_a"].is_locked is False

        # Command listing for Parent A's device must return 404
        assert cb.get(f"/commands?device_id={da_id}", headers=hb).status_code == 404

    def test_idor_policies_and_pairing_returns_404(self, two_tenant_world):
        w = two_tenant_world
        cb, hb = w["client_b"], w["headers_b"]
        ca_id = w["child_a"].id
        pa_id = w["policy_a"].id

        assert cb.get(f"/children/{ca_id}/policies", headers=hb).status_code == 404
        assert cb.get(f"/children/{ca_id}/policies/active", headers=hb).status_code == 404
        assert cb.get(f"/children/{ca_id}/policies/{pa_id}", headers=hb).status_code == 404
        assert cb.get(f"/children/{ca_id}/policies/{pa_id}/integrity", headers=hb).status_code == 404
        assert cb.post(
            f"/children/{ca_id}/policies", json=_valid_policy_payload(), headers=hb
        ).status_code == 404
        assert cb.patch(
            f"/children/{ca_id}/policies/{pa_id}", json={"name": "Pwned"}, headers=hb
        ).status_code == 404
        assert cb.post(
            f"/children/{ca_id}/policies/{pa_id}/activate", headers=hb
        ).status_code == 404
        assert cb.post(
            "/pairing/generate",
            json={"child_id": ca_id, "device_name": "Attacker PC"},
            headers=hb,
        ).status_code == 404

    def test_idor_events_returns_404_including_cross_child_probe(self, two_tenant_world):
        w = two_tenant_world
        cb, hb = w["client_b"], w["headers_b"]
        ca_id = w["child_a"].id
        cb_id = w["child_b"].id
        ev_a_id = w["event_a_recent"].id

        assert cb.get(f"/events?child_id={ca_id}", headers=hb).status_code == 404
        assert cb.get(f"/events/{ev_a_id}?child_id={ca_id}", headers=hb).status_code == 404
        # Probing Parent A's event_id using Parent B's own child_id must also 404
        assert cb.get(f"/events/{ev_a_id}?child_id={cb_id}", headers=hb).status_code == 404

    def test_idor_all_report_endpoints_and_tenant_scoping(self, two_tenant_world):
        w = two_tenant_world
        cb, hb = w["client_b"], w["headers_b"]
        ca_id = w["child_a"].id

        child_scoped_endpoints = [
            f"/reports/usage/daily?child_id={ca_id}",
            f"/reports/usage/weekly?child_id={ca_id}",
            f"/reports/top-apps?child_id={ca_id}",
            f"/reports/top-domains?child_id={ca_id}",
            f"/reports/blocked-count?child_id={ca_id}",
            f"/reports/quota-usage?child_id={ca_id}",
            f"/reports/child-activity?child_id={ca_id}",
            f"/reports/unlock-requests?child_id={ca_id}",
        ]
        for url in child_scoped_endpoints:
            resp = cb.get(url, headers=hb)
            assert resp.status_code == 404, f"Expected 404 for {url}, got {resp.status_code}"

        # Unfiltered aggregate report endpoints must never leak Parent A records
        dev_status = cb.get("/reports/device-status", headers=hb)
        assert dev_status.status_code == 200
        dev_ids = {d["id"] for d in dev_status.json()["devices"]}
        assert w["device_a"].id not in dev_ids
        assert w["device_b"].id in dev_ids

        unlock_resp = cb.get("/reports/unlock-requests", headers=hb)
        assert unlock_resp.status_code == 200
        req_ids = {r["id"] for r in unlock_resp.json()["requests"]}
        assert w["req_a"].id not in req_ids

        audit_hist = cb.get(f"/reports/audit-history?child_id={ca_id}", headers=hb)
        assert audit_hist.status_code == 200
        assert audit_hist.json()["total"] == 0
        assert audit_hist.json()["logs"] == []

    def test_idor_retention_run_isolated_per_parent(self, two_tenant_world, db_session):
        """Parent B running retention must NEVER delete Parent A's old events."""
        w = two_tenant_world
        cb, hb = w["client_b"], w["headers_b"]
        ev_a_old_id = w["event_a_old"].id
        ev_b_old_id = w["event_b_old"].id

        resp = cb.post("/reports/retention/run?retention_days=90", headers=hb)
        assert resp.status_code == 200
        assert resp.json()["deleted_events"] == 1

        db_session.expire_all()
        assert db_session.get(Event, ev_b_old_id) is None
        assert db_session.get(Event, ev_a_old_id) is not None

    def test_idor_access_requests_and_audit_logs_returns_404(self, two_tenant_world, db_session):
        w = two_tenant_world
        cb, hb = w["client_b"], w["headers_b"]
        ca_id = w["child_a"].id
        req_a_id = w["req_a"].id

        assert cb.get(f"/access-requests?child_id={ca_id}", headers=hb).status_code == 404

        unfiltered = cb.get("/access-requests", headers=hb)
        assert unfiltered.status_code == 200
        assert all(r["id"] != req_a_id for r in unfiltered.json()["requests"])

        resolve = cb.patch(
            f"/access-requests/{req_a_id}",
            params={"status": "approved", "parent_reply": "Hijack"},
            headers=hb,
        )
        assert resolve.status_code == 404
        db_session.refresh(w["req_a"])
        assert w["req_a"].status == "pending"

        assert cb.get(f"/audit-logs/{w['log_a'].id}", headers=hb).status_code == 404


class TestCrossDeviceAgentIsolation:
    """Device B Bearer token must never act on Device A / Child A resources."""

    def test_device_b_cannot_spoof_events_or_ack_commands_or_requests_of_device_a(
        self, client, two_tenant_world, db_session
    ):
        w = two_tenant_world
        bearer_b = {"Authorization": f"Bearer {w['token_b']}"}
        now_iso = datetime.now(timezone.utc).isoformat()

        # Spoof single event for Device A -> 403
        ev_resp = client.post(
            "/events",
            json={
                "ts": now_iso,
                "device_id": w["device_a"].id,
                "child_id": w["child_a"].id,
                "type": "app_start",
                "subject": "calc.exe",
                "duration_sec": 10,
                "policy_id": w["policy_a"].id,
            },
            headers=bearer_b,
        )
        assert ev_resp.status_code == 403

        # Spoof batch event for Device A -> 403
        batch_resp = client.post(
            "/events/batch",
            json={
                "events": [
                    {
                        "ts": now_iso,
                        "device_id": w["device_a"].id,
                        "child_id": w["child_a"].id,
                        "type": "app_start",
                        "subject": "calc.exe",
                        "duration_sec": 10,
                        "policy_id": w["policy_a"].id,
                    }
                ]
            },
            headers=bearer_b,
        )
        assert batch_resp.status_code == 403

        # Acknowledge Device A's pending command -> 404
        ack_resp = client.post(f"/commands/{w['cmd_a'].id}/ack", headers=bearer_b)
        assert ack_resp.status_code == 404
        db_session.refresh(w["cmd_a"])
        assert w["cmd_a"].status == "pending"

        # Create access request on behalf of Child A / Device A -> 403
        ar_resp = client.post(
            "/access-requests",
            params={
                "child_id": w["child_a"].id,
                "device_id": w["device_a"].id,
                "request_type": "extra_time",
                "requested_value": "30",
                "reason": "Spoofed",
            },
            headers=bearer_b,
        )
        assert ar_resp.status_code == 403

        # Agent policy fetch returns only Child B's policy, never Child A's
        pol_resp = client.get("/api/agent/policy", headers=bearer_b)
        assert pol_resp.status_code == 200
        assert pol_resp.json()["policy"]["child_id"] == w["child_b"].id


class TestCSRFAndOriginEnforcement:
    """All mutating Parent routes must reject missing/wrong CSRF and disallowed Origins with 403."""

    def _build_mutations(self, w: dict) -> list[tuple[str, str, dict | None]]:
        ca_id = w["child_a"].id
        da_id = w["device_a"].id
        pa_id = w["policy_a"].id
        ra_id = w["req_a"].id
        return [
            ("POST", "/children", {"name": "New Child", "age": 8}),
            ("PATCH", f"/children/{ca_id}", {"name": "Renamed"}),
            ("DELETE", f"/children/{ca_id}", None),
            ("PATCH", f"/devices/{da_id}", {"name": "Renamed Dev"}),
            ("DELETE", f"/devices/{da_id}", None),
            (
                "POST",
                f"/devices/{da_id}/commands",
                {"child_id": ca_id, "command": "unlock"},
            ),
            ("POST", f"/children/{ca_id}/policies", _valid_policy_payload()),
            ("PATCH", f"/children/{ca_id}/policies/{pa_id}", {"name": "Updated"}),
            ("POST", f"/children/{ca_id}/policies/{pa_id}/activate", None),
            ("POST", "/pairing/generate", {"child_id": ca_id, "device_name": "PC"}),
            ("PATCH", f"/access-requests/{ra_id}?status=approved", None),
            ("POST", "/reports/retention/run?retention_days=90", None),
            ("POST", "/auth/logout", None),
        ]

    def test_missing_csrf_header_returns_403_across_all_mutating_routes(self, two_tenant_world):
        w = two_tenant_world
        ca = w["client_a"]
        no_csrf_headers = {"Origin": ALLOWED_ORIGIN}

        for method, path, body in self._build_mutations(w):
            resp = ca.request(method, path, json=body, headers=no_csrf_headers)
            assert resp.status_code == 403, f"{method} {path} without CSRF returned {resp.status_code}"

    def test_mismatched_csrf_header_returns_403_across_all_mutating_routes(self, two_tenant_world):
        w = two_tenant_world
        ca = w["client_a"]
        bad_csrf_headers = {
            "Origin": ALLOWED_ORIGIN,
            "X-CSRF-Token": "forged-csrf-token-value",
        }

        for method, path, body in self._build_mutations(w):
            resp = ca.request(method, path, json=body, headers=bad_csrf_headers)
            assert resp.status_code == 403, f"{method} {path} with bad CSRF returned {resp.status_code}"

    @pytest.mark.parametrize(
        "bad_origin",
        [
            "https://evil.attacker.example",
            "http://localhost:5173.evil.example",
            "http://localhost:9999",
        ],
    )
    def test_disallowed_origin_returns_403_across_all_mutating_routes(
        self, two_tenant_world, bad_origin
    ):
        w = two_tenant_world
        ca = w["client_a"]
        csrf = ca.cookies.get("ogk_csrf", "")
        bad_origin_headers = {"Origin": bad_origin, "X-CSRF-Token": csrf}

        for method, path, body in self._build_mutations(w):
            resp = ca.request(method, path, json=body, headers=bad_origin_headers)
            assert resp.status_code == 403, (
                f"{method} {path} with Origin={bad_origin} returned {resp.status_code}"
            )

    def test_login_and_register_reject_disallowed_origin_with_403(self, client):
        evil_headers = {"Origin": "https://phishing.evil.example"}
        reg = client.post(
            "/auth/register",
            json={
                "full_name": "Victim",
                "email": "victim@example.com",
                "password": "VictimPass123!",
                "confirm_password": "VictimPass123!",
                "consent_accepted": True,
            },
            headers=evil_headers,
        )
        assert reg.status_code == 403

        login = client.post(
            "/auth/login",
            json={"email": "victim@example.com", "password": "VictimPass123!"},
            headers=evil_headers,
        )
        assert login.status_code == 403

    MUTATING_HTTP_METHODS: set[str] = {"POST", "PUT", "PATCH", "DELETE"}

    # Explicit allowlist of intentionally non-CSRF mutating endpoints:
    # ONLY public auth endpoints (/auth/login, /auth/register) and
    # Agent Bearer-token / pairing endpoints.
    NON_CSRF_MUTATING_ALLOWLIST: set[tuple[str, str]] = {
        ("POST", "/auth/login"),
        ("POST", "/auth/register"),
        ("POST", "/pairing/verify"),
        ("POST", "/pairing/refresh"),
        ("POST", "/heartbeat"),
        ("POST", "/events"),
        ("POST", "/events/batch"),
        ("POST", "/commands/{command_id}/ack"),
        ("POST", "/access-requests"),
    }

    @classmethod
    def _collect_dependant_calls(cls, dependant) -> set:
        """Recursively collect all dependency callables on a FastAPI Dependant tree."""
        calls = set()
        call = getattr(dependant, "call", None)
        if call is not None:
            calls.add(call)
        for sub in getattr(dependant, "dependencies", ()) or ():
            calls.update(cls._collect_dependant_calls(sub))
        return calls

    @staticmethod
    def _materialize_mutating_request(
        method: str, route_path: str, w: dict
    ) -> tuple[str, dict | None]:
        """Build a concrete URL (with query params if needed) and JSON payload for any route."""
        ca_id = w["child_a"].id
        da_id = w["device_a"].id
        pa_id = w["policy_a"].id
        ra_id = w["req_a"].id
        cmd_id = w["cmd_a"].id
        ev_id = str(w["event_a_recent"].id)
        log_id = str(w["log_a"].id) if w["log_a"] is not None else "1"

        known_requests: dict[tuple[str, str], tuple[str, dict | None]] = {
            ("POST", "/children"): ("/children", {"name": "Auto Child", "age": 9}),
            ("PATCH", "/children/{child_id}"): (f"/children/{ca_id}", {"name": "Renamed"}),
            ("DELETE", "/children/{child_id}"): (f"/children/{ca_id}", None),
            ("PATCH", "/devices/{device_id}"): (f"/devices/{da_id}", {"name": "Renamed Dev"}),
            ("DELETE", "/devices/{device_id}"): (f"/devices/{da_id}", None),
            ("POST", "/devices/{device_id}/commands"): (
                f"/devices/{da_id}/commands",
                {"child_id": ca_id, "command": "unlock"},
            ),
            ("POST", "/children/{child_id}/policies"): (
                f"/children/{ca_id}/policies",
                _valid_policy_payload(),
            ),
            ("PATCH", "/children/{child_id}/policies/{policy_id}"): (
                f"/children/{ca_id}/policies/{pa_id}",
                {"name": "Updated"},
            ),
            ("POST", "/children/{child_id}/policies/{policy_id}/activate"): (
                f"/children/{ca_id}/policies/{pa_id}/activate",
                None,
            ),
            ("POST", "/pairing/generate"): (
                "/pairing/generate",
                {"child_id": ca_id, "device_name": "Auto PC"},
            ),
            ("PATCH", "/access-requests/{request_id}"): (
                f"/access-requests/{ra_id}?status=approved",
                None,
            ),
            ("POST", "/reports/retention/run"): (
                "/reports/retention/run?retention_days=90",
                None,
            ),
            ("POST", "/auth/logout"): ("/auth/logout", None),
        }
        if (method, route_path) in known_requests:
            return known_requests[(method, route_path)]

        # Generic fallback for any newly added future route so auto-discovery still hits it live
        substitutions = {
            "{child_id}": ca_id,
            "{device_id}": da_id,
            "{policy_id}": pa_id,
            "{request_id}": ra_id,
            "{command_id}": cmd_id,
            "{event_id}": ev_id,
            "{log_id}": log_id,
        }
        concrete_url = route_path
        for placeholder, val in substitutions.items():
            concrete_url = concrete_url.replace(placeholder, val)
        concrete_url = re.sub(r"\{[^}]+\}", "dummy-id", concrete_url)
        fallback_body = {} if method in {"POST", "PUT", "PATCH"} else None
        return concrete_url, fallback_body

    @classmethod
    def _iter_effective_routes(cls, routes):
        """Yield all effective route / route-context entries from FastAPI `app.routes`.

        Supports both classic FastAPI (`APIRoute` / `Mount` directly in `app.routes`)
        and FastAPI 0.168+ (`_IncludedRouter.effective_route_contexts()`).
        """
        for entry in routes:
            eff_ctx_fn = getattr(entry, "effective_route_contexts", None)
            if callable(eff_ctx_fn):
                yield from eff_ctx_fn()
            elif getattr(entry, "routes", None):
                yield from cls._iter_effective_routes(entry.routes)
            else:
                yield entry

    def test_exhaustive_fastapi_route_introspection_csrf_and_origin_audit(
        self, two_tenant_world
    ):
        """Auto-discover EVERY mutating route on `backend.app.main:app` and enforce CSRF + Origin."""
        w = two_tenant_world
        ca = w["client_a"]
        valid_csrf = ca.cookies.get("ogk_csrf", "")
        assert ca.cookies.get("ogk_session"), "Expected valid parent ogk_session cookie"
        assert valid_csrf, "Expected valid parent ogk_csrf cookie"

        discovered_mutating: dict[tuple[str, str], object] = {}
        for route in self._iter_effective_routes(backend_app.routes):
            route_methods = set(getattr(route, "methods", None) or ())
            for method in sorted(route_methods & self.MUTATING_HTTP_METHODS):
                discovered_mutating[(method, route.path)] = route

        # Ensure allowlist contains no stale/non-existent routes
        missing_allowlisted = self.NON_CSRF_MUTATING_ALLOWLIST - set(discovered_mutating.keys())
        assert not missing_allowlisted, (
            f"Allowlist contains routes not present on app: {sorted(missing_allowlisted)}"
        )

        # Public auth routes in allowlist must still enforce Origin via require_csrf_or_origin
        for public_auth_key in [("POST", "/auth/login"), ("POST", "/auth/register")]:
            auth_route = discovered_mutating[public_auth_key]
            assert getattr(auth_route, "dependant", None) is not None
            auth_deps = self._collect_dependant_calls(auth_route.dependant)
            assert require_csrf_or_origin in auth_deps, (
                f"{public_auth_key} must depend on require_csrf_or_origin"
            )

        audited_parent_routes: list[tuple[str, str]] = []
        for (method, route_path), route in sorted(discovered_mutating.items()):
            if (method, route_path) in self.NON_CSRF_MUTATING_ALLOWLIST:
                continue

            dependant = getattr(route, "dependant", None)
            assert dependant is not None, (
                f"Mutating route {method} {route_path} must expose a FastAPI Dependant tree"
            )

            # (a) Static dependency tree audit:
            # POST /auth/logout and POST /children/{child_id}/reward-tasks/{task_id}/submit
            # use require_csrf_allow_child_view (Origin + CSRF without blocking scoped child-view);
            # all other mutating parent routes must depend on require_csrf.
            dep_calls = self._collect_dependant_calls(dependant)
            if (method, route_path) in {
                ("POST", "/auth/logout"),
                ("POST", "/children/{child_id}/reward-tasks/{task_id}/submit"),
            }:
                assert require_csrf_allow_child_view in dep_calls, (
                    f"{method} {route_path} must depend on require_csrf_allow_child_view!"
                )
            else:
                assert require_csrf in dep_calls, (
                    f"UNGUARDED MUTATING ROUTE: {method} {route_path} does not depend on require_csrf!"
                )

            concrete_url, body = self._materialize_mutating_request(method, route_path, w)

            # (b) Live request with valid parent session cookie + missing X-CSRF-Token -> 403
            resp_no_csrf = ca.request(
                method,
                concrete_url,
                json=body,
                headers={"Origin": ALLOWED_ORIGIN},
            )
            assert resp_no_csrf.status_code == 403, (
                f"{method} {route_path} ({concrete_url}) without X-CSRF-Token returned "
                f"{resp_no_csrf.status_code}: {resp_no_csrf.text}"
            )

            # (c) Live request with valid parent session + valid CSRF + disallowed Origin -> 403
            resp_evil_origin = ca.request(
                method,
                concrete_url,
                json=body,
                headers={
                    "Origin": "https://evil.example",
                    "X-CSRF-Token": valid_csrf,
                },
            )
            assert resp_evil_origin.status_code == 403, (
                f"{method} {route_path} ({concrete_url}) with Origin=https://evil.example returned "
                f"{resp_evil_origin.status_code}: {resp_evil_origin.text}"
            )

            audited_parent_routes.append((method, route_path))

        assert len(audited_parent_routes) >= 13, (
            f"Expected at least 13 audited mutating parent routes, got {len(audited_parent_routes)}"
        )
        # Confirm none of the rejected 403 probes mutated or revoked the parent session
        assert ca.get("/auth/me").status_code == 200

    def test_stale_session_cookie_does_not_block_login(self, client):
        """An expired/revoked HttpOnly ogk_session cookie must not lock users out of /auth/login."""
        email = "stale-cookie-parent@example.com"
        password = "StrongPassword123!"
        reg = client.post(
            "/auth/register",
            json={
                "full_name": "Stale Cookie Parent",
                "email": email,
                "password": password,
                "confirm_password": password,
                "consent_accepted": True,
            },
            headers={"Origin": ALLOWED_ORIGIN},
        )
        assert reg.status_code == 201, reg.text

        stale_client = TestClient(backend_app)
        stale_client.cookies.set("ogk_session", "stale-expired-or-revoked-session-token")
        stale_client.cookies.set("ogk_csrf", "stale-csrf-token")

        # Evil Origin with stale cookie must STILL be rejected with 403
        bad_origin = stale_client.post(
            "/auth/login",
            json={"email": email, "password": password},
            headers={"Origin": "https://evil.example", "X-CSRF-Token": "stale-csrf-token"},
        )
        assert bad_origin.status_code == 403

        # Valid Origin with stale cookie must succeed and issue fresh cookies
        ok_resp = stale_client.post(
            "/auth/login",
            json={"email": email, "password": password},
            headers={"Origin": ALLOWED_ORIGIN, "X-CSRF-Token": "stale-csrf-token"},
        )
        assert ok_resp.status_code == 200, ok_resp.text
        assert stale_client.get("/auth/me").status_code == 200

        # Once authenticated with a VALID session, missing/invalid CSRF on /auth/login still returns 403
        active_bad_csrf = stale_client.post(
            "/auth/login",
            json={"email": email, "password": password},
            headers={"Origin": ALLOWED_ORIGIN, "X-CSRF-Token": "wrong-csrf"},
        )
        assert active_bad_csrf.status_code == 403
        stale_client.close()


class TestPairingReplayExpiryAndLockout:
    """Negative tests for pairing code reuse (422), expiry (410), and brute-force lockout (422)."""

    def test_reused_pairing_code_rejected_with_422(self, two_tenant_world, db_session):
        w = two_tenant_world
        ca, ha = w["client_a"], w["headers_a"]
        child_id = w["child_a"].id

        gen = ca.post(
            "/pairing/generate",
            json={"child_id": child_id, "device_name": "One-Time Laptop"},
            headers=ha,
        )
        assert gen.status_code == 200
        code = gen.json()["code"]

        first = ca.post("/pairing/verify", json={"child_id": child_id, "code": code})
        assert first.status_code == 200

        before_count = db_session.query(Device).filter_by(child_id=child_id).count()
        replay = ca.post("/pairing/verify", json={"child_id": child_id, "code": code})
        assert replay.status_code == 422
        after_count = db_session.query(Device).filter_by(child_id=child_id).count()
        assert after_count == before_count

    def test_expired_pairing_code_rejected_with_410(self, two_tenant_world, db_session):
        w = two_tenant_world
        ca, ha = w["client_a"], w["headers_a"]
        child_id = w["child_a"].id

        gen = ca.post(
            "/pairing/generate",
            json={"child_id": child_id, "device_name": "Expired Laptop"},
            headers=ha,
        )
        assert gen.status_code == 200
        code = gen.json()["code"]

        pc = (
            db_session.query(PairingCode)
            .filter_by(child_id=child_id, device_name="Expired Laptop")
            .one()
        )
        pc.expires_at = datetime.now(timezone.utc) - timedelta(seconds=5)
        db_session.commit()

        expired_resp = ca.post("/pairing/verify", json={"child_id": child_id, "code": code})
        assert expired_resp.status_code == 410

    def test_exhausted_pairing_code_rejects_even_correct_code_with_422(self, two_tenant_world):
        w = two_tenant_world
        ca, ha = w["client_a"], w["headers_a"]
        child_id = w["child_a"].id

        gen = ca.post(
            "/pairing/generate",
            json={"child_id": child_id, "device_name": "BruteForce Target"},
            headers=ha,
        )
        assert gen.status_code == 200
        real_code = gen.json()["code"]

        wrong_code = "ZZZZZZZZ" if real_code != "ZZZZZZZZ" else "YYYYYYYY"
        for _ in range(PAIRING_CODE_MAX_ATTEMPTS):
            r = ca.post("/pairing/verify", json={"child_id": child_id, "code": wrong_code})
            assert r.status_code == 422

        # Even the genuine code must now fail with 422
        after_exhaust = ca.post("/pairing/verify", json={"child_id": child_id, "code": real_code})
        assert after_exhaust.status_code == 422


class TestLoginRateLimitLockout:
    """Account lockout after 5 failed attempts must return 429 even if correct password is sent."""

    def test_lockout_blocks_even_valid_password_with_429(self, client):
        email = "lockout-target@example.com"
        correct_pw = "CorrectHorseBattery2026!"

        reg = client.post(
            "/auth/register",
            json={
                "full_name": "Lockout Target",
                "email": email,
                "password": correct_pw,
                "confirm_password": correct_pw,
                "consent_accepted": True,
            },
            headers={"Origin": ALLOWED_ORIGIN},
        )
        assert reg.status_code == 201

        fresh = TestClient(client.app)
        try:
            for _ in range(5):
                bad = fresh.post(
                    "/auth/login",
                    json={"email": email, "password": "WrongPassword999!"},
                    headers={"Origin": ALLOWED_ORIGIN},
                )
                assert bad.status_code == 401

            # 6th attempt WITH THE CORRECT PASSWORD must still be rejected with 429!
            locked_resp = fresh.post(
                "/auth/login",
                json={"email": email, "password": correct_pw},
                headers={"Origin": ALLOWED_ORIGIN},
            )
            assert locked_resp.status_code == 429
        finally:
            fresh.close()


class TestCSVFormulaInjectionAndReportsHardening:
    """Verify CSV formula injection defense and JSON-only report endpoints."""

    @pytest.mark.parametrize(
        "dangerous_input",
        [
            "=cmd|'/C calc'!A0",
            "+cmd|'/C calc'!A0",
            "-2+3+cmd|'/C calc'!A0",
            "@SUM(1+1)*cmd|'/C calc'!A0",
            "\t=1+1",
            "\r=1+1",
            "\n+1+1",
            "   =HYPERLINK(\"http://evil.example\",\"click\")",
            "  @IMPORTXML(\"http://evil.example\",\"//a\")",
        ],
    )
    def test_sanitize_csv_cell_neutralizes_formula_triggers(self, dangerous_input):
        sanitized = sanitize_csv_cell(dangerous_input)
        assert sanitized.startswith("'"), f"Failed to escape formula payload: {dangerous_input!r}"
        assert sanitized == f"'{dangerous_input}"

    def test_sanitize_csv_cell_preserves_safe_values_and_numbers(self):
        assert sanitize_csv_cell("chrome.exe") == "chrome.exe"
        assert sanitize_csv_cell("Bé Minh (Demo)") == "Bé Minh (Demo)"
        assert sanitize_csv_cell(90) == "90"
        assert sanitize_csv_cell(-15) == "-15"
        assert sanitize_csv_cell(12.5) == "12.5"
        assert sanitize_csv_cell(None) == ""
        assert sanitize_csv_cell("") == ""

    def test_reports_endpoints_serve_json_and_handle_formula_subjects_safely(
        self, two_tenant_world, db_session
    ):
        w = two_tenant_world
        ca, ha = w["client_a"], w["headers_a"]
        child_id = w["child_a"].id

        # Insert formula-prefixed telemetry & unlock request reason
        db_session.add(
            Event(
                ts=datetime.now(timezone.utc),
                device_id=w["device_a"].id,
                child_id=child_id,
                type="app_start",
                subject="=cmd|'/C calc'!A0.exe",
                duration_sec=120,
                policy_id=w["policy_a"].id,
            )
        )
        db_session.add(
            AccessRequest(
                id="sec-req-formula",
                child_id=child_id,
                device_id=w["device_a"].id,
                request_type="extra_time",
                requested_value="15",
                reason="=HYPERLINK(\"http://evil.example\")",
                status="pending",
                created_at=datetime.now(timezone.utc),
            )
        )
        db_session.commit()

        for path in [
            f"/reports/top-apps?child_id={child_id}",
            f"/reports/top-domains?child_id={child_id}",
            f"/reports/unlock-requests?child_id={child_id}",
        ]:
            resp = ca.get(path, headers=ha)
            assert resp.status_code == 200
            assert resp.headers["content-type"].startswith("application/json")

        unlock_data = ca.get(f"/reports/unlock-requests?child_id={child_id}", headers=ha).json()
        reasons = {r["id"]: r["reason"] for r in unlock_data["requests"]}
        assert "sec-req-formula" in reasons
        assert sanitize_csv_cell(reasons["sec-req-formula"]).startswith("'")


class TestDemoSeedScript:
    """Verify `backend/scripts/seed_demo.py` key generation & idempotent DB seeding."""

    def test_seed_demo_is_idempotent_and_signs_with_ed25519(self, tmp_path: Path, monkeypatch):
        monkeypatch.delenv("POLICY_ED25519_PRIVATE_KEY_B64", raising=False)
        monkeypatch.delenv("POLICY_ED25519_PUBLIC_KEY_B64", raising=False)
        monkeypatch.delenv("POLICY_SIGNING_KEY_ID", raising=False)

        env_file = tmp_path / ".env"
        db_file = tmp_path / "demo_seed_test.db"
        db_url = f"sqlite:///{db_file.as_posix()}"

        key_info_1 = ensure_demo_ed25519_keys(env_path=env_file, write_env=True)
        assert key_info_1["generated_new"] is True
        assert env_file.exists()
        assert verify_ed25519_keypair_b64(
            key_info_1["private_key_b64"], key_info_1["public_key_b64"]
        )

        # Second call reuses the exact same keypair (idempotent across restarts)
        monkeypatch.delenv("POLICY_ED25519_PRIVATE_KEY_B64", raising=False)
        monkeypatch.delenv("POLICY_ED25519_PUBLIC_KEY_B64", raising=False)
        key_info_2 = ensure_demo_ed25519_keys(env_path=env_file, write_env=True)
        assert key_info_2["generated_new"] is False
        assert key_info_2["public_key_b64"] == key_info_1["public_key_b64"]

        # Fresh DB before tables exist needs no pre-stamp; create_all DB without alembic_version needs "head"
        assert check_alembic_stamp_needed(db_url) == ""

        # First DB seed creates Demo Parent, Demo Child, and Active Demo Policy
        seed_1 = seed_demo_database(
            database_url=db_url,
            private_key_b64=key_info_1["private_key_b64"],
            public_key_b64=key_info_1["public_key_b64"],
        )
        assert check_alembic_stamp_needed(db_url) == "head"
        assert seed_1["parent_created"] is True
        assert seed_1["parent_email"] == DEMO_PARENT_EMAIL
        assert seed_1["child_created"] is True
        assert seed_1["child_name"] == DEMO_CHILD_NAME
        assert seed_1["policy_created"] is True
        assert seed_1["policy_version"] == 1
        assert seed_1["ed25519_signature_verified"] is True

        # Second DB seed is completely idempotent (no duplicate rows or versions)
        seed_2 = seed_demo_database(
            database_url=db_url,
            private_key_b64=key_info_1["private_key_b64"],
            public_key_b64=key_info_1["public_key_b64"],
        )
        assert seed_2["parent_created"] is False
        assert seed_2["child_created"] is False
        assert seed_2["policy_created"] is False
        assert seed_2["parent_id"] == seed_1["parent_id"]
        assert seed_2["child_id"] == seed_1["child_id"]
        assert seed_2["policy_id"] == seed_1["policy_id"]
        assert seed_2["policy_version"] == 1

        # Verify seeded Demo Parent password authenticates cleanly
        from sqlalchemy import create_engine
        from sqlalchemy.orm import Session
        from backend.app.services.auth import AuthService

        eng = create_engine(db_url)
        try:
            with Session(eng) as db:
                auth_svc = AuthService(db)
                parent, session_tok, csrf_tok = auth_svc.login(
                    email=DEMO_PARENT_EMAIL,
                    password=DEMO_PARENT_PASSWORD,
                )
                assert parent.id == seed_1["parent_id"]
                assert session_tok and csrf_tok
        finally:
            eng.dispose()

    def test_seed_demo_cli_double_run_preserves_keypair_child_id_and_monotonic_policy_version(
        self, tmp_path: Path, monkeypatch
    ):
        """Running `seed_demo` CLI repeatedly keeps keypair, child_id, and monotonic policy_version."""
        from sqlalchemy import create_engine, select
        from sqlalchemy.orm import Session

        for var in (
            "POLICY_ED25519_PRIVATE_KEY_B64",
            "POLICY_ED25519_PUBLIC_KEY_B64",
            "POLICY_SIGNING_KEY_ID",
        ):
            monkeypatch.delenv(var, raising=False)

        env_file = tmp_path / ".env"
        db_file = tmp_path / "double_run_seed.db"
        db_url = f"sqlite:///{db_file.as_posix()}"

        # Run 1
        assert seed_demo_main(["--env-file", str(env_file), "--database-url", db_url]) == 0
        env_after_1 = parse_env_file(env_file)
        priv_1 = env_after_1["POLICY_ED25519_PRIVATE_KEY_B64"]
        pub_1 = env_after_1["POLICY_ED25519_PUBLIC_KEY_B64"]
        assert verify_ed25519_keypair_b64(priv_1, pub_1)

        # Clear process env to simulate a brand-new shell invocation before Run 2
        monkeypatch.delenv("POLICY_ED25519_PRIVATE_KEY_B64", raising=False)
        monkeypatch.delenv("POLICY_ED25519_PUBLIC_KEY_B64", raising=False)

        # Run 2 (consecutive against same DB + .env)
        assert seed_demo_main(["--env-file", str(env_file), "--database-url", db_url]) == 0
        env_after_2 = parse_env_file(env_file)
        assert env_after_2["POLICY_ED25519_PRIVATE_KEY_B64"] == priv_1
        assert env_after_2["POLICY_ED25519_PUBLIC_KEY_B64"] == pub_1

        eng = create_engine(db_url)
        try:
            with Session(eng) as db:
                children = db.execute(select(Child)).scalars().all()
                assert len(children) == 1
                demo_child = children[0]
                assert demo_child.id == DEMO_CHILD_ID

                active_p1 = db.execute(
                    select(Policy).where(
                        Policy.child_id == demo_child.id,
                        Policy.is_active == True,  # noqa: E712
                    )
                ).scalar_one()
                assert active_p1.version == 1

                # Simulate Parent upgrading policy to v3 and activating it
                active_p1.is_active = False
                upgraded = Policy(
                    id="policy-demo-be-minh-v3",
                    child_id=demo_child.id,
                    name="Upgraded Policy v3",
                    version=3,
                    is_active=True,
                    weekday_limit_min=100,
                    weekend_limit_min=180,
                    group_limits_json=active_p1.group_limits_json,
                    schedule_matrix_json=active_p1.schedule_matrix_json,
                    app_rules_json=active_p1.app_rules_json,
                    blocked_web_categories_json=active_p1.blocked_web_categories_json,
                    blocked_domains_json=active_p1.blocked_domains_json,
                    allowed_domains_json=active_p1.allowed_domains_json,
                    safe_search_enabled=True,
                    created_by_parent_id=active_p1.created_by_parent_id,
                )
                db.add(upgraded)
                db.commit()

            # Run 3 after policy upgrade: must NEVER downgrade or reset v3 -> v1
            monkeypatch.delenv("POLICY_ED25519_PRIVATE_KEY_B64", raising=False)
            monkeypatch.delenv("POLICY_ED25519_PUBLIC_KEY_B64", raising=False)
            assert seed_demo_main(["--env-file", str(env_file), "--database-url", db_url]) == 0
            env_after_3 = parse_env_file(env_file)
            assert env_after_3["POLICY_ED25519_PUBLIC_KEY_B64"] == pub_1

            with Session(eng) as db:
                active_after_3 = db.execute(
                    select(Policy).where(
                        Policy.child_id == DEMO_CHILD_ID,
                        Policy.is_active == True,  # noqa: E712
                    )
                ).scalar_one()
                assert active_after_3.version == 3

                # Even if all policies are deactivated, re-seeding must advance monotonically (v4 >= v3)
                active_after_3.is_active = False
                db.commit()

            assert seed_demo_main(["--env-file", str(env_file), "--database-url", db_url]) == 0
            with Session(eng) as db:
                active_after_4 = db.execute(
                    select(Policy).where(
                        Policy.child_id == DEMO_CHILD_ID,
                        Policy.is_active == True,  # noqa: E712
                    )
                ).scalar_one()
                assert active_after_4.version == 4
        finally:
            eng.dispose()

    @pytest.mark.skipif(sys.platform != "win32", reason="PowerShell run-demo.ps1 test is Windows-only")
    def test_run_demo_ps1_dry_run_twice_preserves_keypair_child_id_and_policy_version(
        self, tmp_path: Path
    ):
        """Running `run-demo.ps1 -DryRun` twice consecutively against same DB + .env is stable."""
        from sqlalchemy import create_engine, select
        from sqlalchemy.orm import Session

        script_path = Path(__file__).resolve().parents[1] / "scripts" / "run-demo.ps1"
        assert script_path.exists()

        env_file = tmp_path / "demo.env"
        db_file = tmp_path / "run_demo_ps1.db"
        db_url = f"sqlite:///{db_file.as_posix()}"

        sub_env = os.environ.copy()
        for key in (
            "POLICY_ED25519_PRIVATE_KEY_B64",
            "POLICY_ED25519_PUBLIC_KEY_B64",
            "POLICY_SIGNING_KEY_ID",
            "OGK_AES_GCM_KEY",
        ):
            sub_env.pop(key, None)
        sub_env["DATABASE_URL"] = db_url

        cmd = [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script_path),
            "-DryRun",
            "-PythonExe",
            sys.executable,
            "-EnvFile",
            str(env_file),
        ]

        # Run 1
        res_1 = subprocess.run(cmd, env=sub_env, capture_output=True, text=True, timeout=90)
        assert res_1.returncode == 0, f"run-demo.ps1 run #1 failed:\n{res_1.stdout}\n{res_1.stderr}"
        env_1 = parse_env_file(env_file)
        priv_1 = env_1["POLICY_ED25519_PRIVATE_KEY_B64"]
        pub_1 = env_1["POLICY_ED25519_PUBLIC_KEY_B64"]
        aes_1 = env_1["OGK_AES_GCM_KEY"]
        assert verify_ed25519_keypair_b64(priv_1, pub_1)
        assert aes_1 and aes_1 not in res_1.stdout

        eng = create_engine(db_url)
        try:
            with Session(eng) as db:
                child_1 = db.execute(select(Child)).scalar_one()
                pol_1 = db.execute(
                    select(Policy).where(
                        Policy.child_id == child_1.id,
                        Policy.is_active == True,  # noqa: E712
                    )
                ).scalar_one()
                child_id_1 = child_1.id
                pol_ver_1 = pol_1.version
                assert child_id_1 == DEMO_CHILD_ID
                assert pol_ver_1 == 1

            # Run 2 (consecutive PowerShell invocation against the exact same DB + .env)
            res_2 = subprocess.run(cmd, env=sub_env, capture_output=True, text=True, timeout=90)
            assert res_2.returncode == 0, (
                f"run-demo.ps1 run #2 failed:\n{res_2.stdout}\n{res_2.stderr}"
            )
            env_2 = parse_env_file(env_file)
            assert env_2["POLICY_ED25519_PRIVATE_KEY_B64"] == priv_1
            assert env_2["POLICY_ED25519_PUBLIC_KEY_B64"] == pub_1
            assert env_2["OGK_AES_GCM_KEY"] == aes_1
            assert aes_1 not in res_2.stdout
            assert f"POLICY_ED25519_PUBLIC_KEY_B64={pub_1}" in res_2.stdout
            assert f'$env:OGK_CHILD_ID = "{child_id_1}"' in res_2.stdout

            with Session(eng) as db:
                child_2 = db.execute(select(Child)).scalar_one()
                pol_2 = db.execute(
                    select(Policy).where(
                        Policy.child_id == child_2.id,
                        Policy.is_active == True,  # noqa: E712
                    )
                ).scalar_one()
                assert child_2.id == child_id_1
                assert pol_2.version >= pol_ver_1
                assert pol_2.version == 1
        finally:
            eng.dispose()
