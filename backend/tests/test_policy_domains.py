"""Regression tests for domain management (ISSUE-05A).

Verifies the full real-mode data flow:
Parent Dashboard -> Backend Policy -> Agent policy download (GET /api/agent/policy),
including domain/subdomain rules being persisted, signed, and delivered to the Agent.
"""

import hashlib
import json

import pytest
from fastapi.testclient import TestClient

from backend.app.models import Parent, Child, Device, Policy
from backend.app.services.auth import hash_password, _hash_token
from backend.app.services.policy_integrity import _canonicalize_policy
from types import SimpleNamespace

from agent.core.crypto import canonicalize_policy_for_verification as _agent_canonicalize

ALLOWED_ORIGIN = "http://localhost:5173"


def _csrf(client: TestClient) -> str:
    return client.cookies.get("ogk_csrf", "")


def _headers(client: TestClient) -> dict:
    headers = {"Origin": ALLOWED_ORIGIN}
    csrf = _csrf(client)
    if csrf:
        headers["X-CSRF-Token"] = csrf
    return headers


def _setup_parent_child(client: TestClient, email: str):
    client.post(
        "/auth/register",
        json={
            "full_name": "Domain Test Parent",
            "email": email,
            "password": "TestPass123",
            "confirm_password": "TestPass123",
            "consent_accepted": True,
        },
        headers={"Origin": ALLOWED_ORIGIN},
    )
    headers = _headers(client)
    child_resp = client.post("/children", json={"name": "Domain Child", "age": 10}, headers=headers)
    child_id = child_resp.json()["id"]
    return headers, child_id


def _policy_payload(child_id, **overrides):
    payload = {
        "name": "Domain Policy",
        "weekday_limit_min": 90,
        "weekend_limit_min": 150,
        "group_limits": {"study_unlimited": True, "study_min": 0, "games_min": 60, "entertainment_min": 60},
        "schedule_matrix": [[1] * 48 for _ in range(7)],
        "app_rules": [],
        "blocked_web_categories": [],
        "blocked_domains": [],
        "allowed_domains": [],
        "safe_search_enabled": True,
    }
    payload.update(overrides)
    return payload


class TestPolicyDomainPersistence:
    def test_create_policy_with_domains_persists_and_returns(self, client, db_session):
        headers, child_id = _setup_parent_child(client, "dom-create@example.com")
        resp = client.post(
            f"/children/{child_id}/policies",
            json=_policy_payload(child_id, blocked_domains=["blocked-demo.example", "example.com/path"],
                                allowed_domains=["khanacademy.org"]),
            headers=headers,
        )
        # URL in blocked_domains must be rejected at validation
        assert resp.status_code == 422

        resp = client.post(
            f"/children/{child_id}/policies",
            json=_policy_payload(child_id, blocked_domains=["blocked-demo.example", "blocked-demo-2.example"],
                                allowed_domains=["khanacademy.org"]),
            headers=headers,
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["blocked_domains"] == ["blocked-demo.example", "blocked-demo-2.example"]
        assert data["allowed_domains"] == ["khanacademy.org"]

        # Activate it so it becomes the active policy, then GET active returns domains.
        client.post(f"/children/{child_id}/policies/{data['id']}/activate", headers=headers)
        active = client.get(f"/children/{child_id}/policies/active", headers=headers)
        assert active.status_code == 200
        pol = active.json()["policy"]
        assert "blocked-demo.example" in pol["blocked_domains"]
        assert "khanacademy.org" in pol["allowed_domains"]

    def test_patch_policy_replaces_domains(self, client, db_session):
        headers, child_id = _setup_parent_child(client, "dom-patch@example.com")
        created = client.post(
            f"/children/{child_id}/policies",
            json=_policy_payload(child_id, blocked_domains=["old-blocked.com"]),
            headers=headers,
        )
        policy_id = created.json()["id"]

        # Activate it so it is the active policy
        client.post(f"/children/{child_id}/policies/{policy_id}/activate", headers=headers)

        patched = client.patch(
            f"/children/{child_id}/policies/{policy_id}",
            json={"blocked_domains": ["new-block.com"], "allowed_domains": ["allow.me"]},
            headers=headers,
        )
        assert patched.status_code == 200
        new_policy_id = patched.json()["id"]
        assert patched.json()["blocked_domains"] == ["new-block.com"]
        assert patched.json()["allowed_domains"] == ["allow.me"]

        # Activate the new version and verify the active policy reflects the domains.
        client.post(f"/children/{child_id}/policies/{new_policy_id}/activate", headers=headers)
        active = client.get(f"/children/{child_id}/policies/active", headers=headers)
        assert active.status_code == 200
        pol = active.json()["policy"]
        assert pol["blocked_domains"] == ["new-block.com"]
        assert pol["allowed_domains"] == ["allow.me"]

    def test_domain_validation_rejects_duplicates_and_urls(self, client, db_session):
        headers, child_id = _setup_parent_child(client, "dom-validate@example.com")
        # duplicate
        resp = client.post(
            f"/children/{child_id}/policies",
            json=_policy_payload(child_id, blocked_domains=["a.com", "a.com"]),
            headers=headers,
        )
        assert resp.status_code == 422
        # URL/path
        resp = client.post(
            f"/children/{child_id}/policies",
            json=_policy_payload(child_id, allowed_domains=["https://evil.example/x"]),
            headers=headers,
        )
        assert resp.status_code == 422


class TestAgentPolicyIncludesDomains:
    def test_agent_download_returns_domains_and_covers_them(self, client, db_session):
        parent = Parent(
            id="dom-agent-parent",
            email="dom-agent@example.com",
            password_hash=hash_password("AgentTestPass123"),
            full_name="Domain Agent Parent",
        )
        db_session.add(parent)
        db_session.commit()
        child = Child(id="dom-agent-child", parent_id=parent.id, name="Domain Agent Child", age=10)
        db_session.add(child)
        db_session.commit()

        device_token = "dom-agent-device-token-0123456789abcdef"
        device = Device(
            id="dom-agent-device",
            child_id=child.id,
            name="Domain Agent Device",
            device_token_hash=_hash_token(device_token),
            applied_policy_version=0,
        )
        db_session.add(device)

        schedule_matrix = [[0] * 48 for _ in range(7)]
        policy = Policy(
            id="dom-agent-policy",
            child_id=child.id,
            name="Domain Agent Policy",
            version=1,
            is_active=True,
            weekday_limit_min=90,
            weekend_limit_min=150,
            group_limits_json={"study_unlimited": True, "study_min": 0, "games_min": 60, "entertainment_min": 30},
            schedule_matrix_json=schedule_matrix,
            app_rules_json=[],
            blocked_web_categories_json=[],
            blocked_domains_json=["blocked-demo.example", "blocked-demo-2.example"],
            allowed_domains_json=["khanacademy.org"],
            safe_search_enabled=True,
            created_by_parent_id=parent.id,
        )
        db_session.add(policy)
        db_session.commit()

        resp = client.get(
            "/api/agent/policy",
            headers={"Authorization": f"Bearer {device_token}"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["policy"]["blocked_domains"] == ["blocked-demo.example", "blocked-demo-2.example"]
        assert body["policy"]["allowed_domains"] == ["khanacademy.org"]

        # The signed canonical payload must include the domain fields so the
        # Agent can verify the domain rules were not tampered with.
        canonical = _canonicalize_policy(policy)
        expected_checksum = hashlib.sha256(canonical.encode()).hexdigest()
        assert body["checksum"] == expected_checksum
        # And the canonical JSON actually contains the domains.
        assert "blocked-demo.example" in canonical
        assert "khanacademy.org" in canonical


class _CanonicalStub:
    """Minimal ORM-like object exposing the attribute names _canonicalize_policy reads."""

    def __init__(self, data):
        self.child_id = data["child_id"]
        self.name = data["name"]
        self.version = data["version"]
        self.weekday_limit_min = data["weekday_limit_min"]
        self.weekend_limit_min = data["weekend_limit_min"]
        self.group_limits_json = data["group_limits"]
        self.schedule_matrix_json = data["schedule_matrix"]
        self.app_rules_json = data["app_rules"]
        self.blocked_web_categories_json = data["blocked_web_categories"]
        self.blocked_domains_json = data["blocked_domains"]
        self.allowed_domains_json = data["allowed_domains"]
        self.safe_search_enabled = data["safe_search_enabled"]


def _canonical_policy_data(**overrides):
    data = {
        "child_id": "child-1",
        "name": "Domain Policy",
        "version": 1,
        "weekday_limit_min": 90,
        "weekend_limit_min": 150,
        "group_limits": {"study_unlimited": True, "study_min": 0, "games_min": 60, "entertainment_min": 30},
        "schedule_matrix": [[1] * 48 for _ in range(7)],
        "app_rules": [],
        "blocked_web_categories": ["adult"],
        "blocked_domains": ["a.com", "b.com"],
        "allowed_domains": ["c.com"],
        "safe_search_enabled": True,
    }
    data.update(overrides)
    return data


class TestPolicyCanonicalParity:
    def test_backend_canonical_matches_agent_with_domains(self):
        data = _canonical_policy_data()
        assert _canonicalize_policy(_CanonicalStub(data)) == _agent_canonicalize(data)

    def test_backend_canonical_matches_agent_with_empty_domains(self):
        data = _canonical_policy_data(blocked_domains=[], allowed_domains=[])
        assert _canonicalize_policy(_CanonicalStub(data)) == _agent_canonicalize(data)

    def test_backend_canonical_changes_when_domains_change(self):
        base = _canonical_policy_data()
        tampered = _canonical_policy_data(blocked_domains=["a.com", "evil.com"])
        assert _canonicalize_policy(_CanonicalStub(base)) != _canonicalize_policy(_CanonicalStub(tampered))
