"""Tests for Policy CRUD API endpoints."""

import pytest
from fastapi.testclient import TestClient
from datetime import datetime, timezone

from backend.app.models import Parent, Child, Policy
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


def _default_group_limits():
    """Default group limits for policy creation."""
    return {
        "study_unlimited": True,
        "study_min": 0,
        "games_min": 60,
        "entertainment_min": 60
    }


def _default_schedule_matrix():
    """Default 7x48 schedule matrix (all allowed)."""
    return [[1] * 48 for _ in range(7)]


def _default_app_rules():
    """Default app rules for policy creation."""
    return []


def _default_blocked_categories():
    """Default blocked web categories."""
    return []


def _create_valid_policy_dict(child_id, parent_id, **overrides):
    """Create a valid policy dict with all required fields."""
    base = {
        "child_id": child_id,
        "name": "Test Policy",
        "version": 1,
        "is_active": False,
        "weekday_limit_min": 90,
        "weekend_limit_min": 150,
        "group_limits_json": _default_group_limits(),
        "schedule_matrix_json": _default_schedule_matrix(),
        "app_rules_json": _default_app_rules(),
        "blocked_web_categories_json": _default_blocked_categories(),
        "safe_search_enabled": True,
        "created_by_parent_id": parent_id
    }
    base.update(overrides)
    return base


class TestPoliciesList:
    """Test GET /children/{child_id}/policies endpoint."""

    def test_list_policies_empty(self, client, db_session):
        """Child with no policies returns empty list."""
        headers, child_id, _ = _create_test_setup(client, db_session, "listpol@example.com")

        response = client.get(f"/children/{child_id}/policies", headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert data["policies"] == []

    def test_list_policies_success(self, client, db_session):
        """Parent can list policies for their child."""
        headers, child_id, parent_id = _create_test_setup(client, db_session, "listpol2@example.com")

        # Create policies directly in DB
        policy1 = Policy(**_create_valid_policy_dict(child_id, parent_id, id="pol-1", name="Policy 1", version=1, is_active=False))
        policy2 = Policy(**_create_valid_policy_dict(child_id, parent_id, id="pol-2", name="Policy 2", version=2, is_active=True))
        db_session.add_all([policy1, policy2])
        db_session.commit()

        response = client.get(f"/children/{child_id}/policies", headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert len(data["policies"]) == 2
        # Should be ordered by version desc
        assert data["policies"][0]["version"] == 2
        assert data["policies"][1]["version"] == 1

    def test_list_policies_unauthenticated(self, client, db_session):
        """Unauthenticated GET request returns 401."""
        headers, child_id, _ = _create_test_setup(client, db_session, "listunauth@example.com")

        # Use a fresh client without cookies for unauthenticated request
        fresh_client = TestClient(client.app)
        response = fresh_client.get(f"/children/{child_id}/policies", headers={"Origin": ALLOWED_ORIGIN})
        assert response.status_code == 401

    def test_list_policies_other_parent_child(self, client, db_session):
        """Parent A cannot list policies for Parent B's child."""
        headers_a, child_id_a, parent_id_a = _create_test_setup(client, db_session, "parentApol@example.com")
        policy_a = Policy(**_create_valid_policy_dict(child_id_a, parent_id_a, id="pol-a", name="Policy A", version=1, is_active=True))
        db_session.add(policy_a)
        db_session.commit()

        client_b = TestClient(client.app)
        headers_b, child_id_b, _ = _create_test_setup(client_b, db_session, "parentBpol@example.com")

        response = client.get(f"/children/{child_id_b}/policies", headers=headers_a)
        assert response.status_code == 404
        assert "Child not found" in response.json()["detail"]


class TestPoliciesGetActive:
    """Test GET /children/{child_id}/policies/active endpoint."""

    def test_get_active_policy_success(self, client, db_session):
        """Parent can get active policy for their child."""
        headers, child_id, parent_id = _create_test_setup(client, db_session, "activepol@example.com")

        policy = Policy(**_create_valid_policy_dict(child_id, parent_id, id="active-pol", name="Active Policy", version=1, is_active=True))
        db_session.add(policy)
        db_session.commit()

        response = client.get(f"/children/{child_id}/policies/active", headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert data["policy"]["name"] == "Active Policy"
        assert data["policy_version"] == 1

    def test_get_active_policy_not_found(self, client, db_session):
        """No active policy returns 404."""
        headers, child_id, _ = _create_test_setup(client, db_session, "noactive@example.com")

        response = client.get(f"/children/{child_id}/policies/active", headers=headers)
        assert response.status_code == 404
        assert "No active policy found" in response.json()["detail"]

    def test_get_active_policy_other_parent(self, client, db_session):
        """Parent A cannot get active policy for Parent B's child."""
        headers_a, child_id_a, parent_id_a = _create_test_setup(client, db_session, "parentAact@example.com")
        policy_a = Policy(**_create_valid_policy_dict(child_id_a, parent_id_a, id="act-a", name="Active A", version=1, is_active=True))
        db_session.add(policy_a)
        db_session.commit()

        client_b = TestClient(client.app)
        headers_b, child_id_b, _ = _create_test_setup(client_b, db_session, "parentBact@example.com")

        response = client.get(f"/children/{child_id_b}/policies/active", headers=headers_a)
        assert response.status_code == 404
        assert "Child not found" in response.json()["detail"]


class TestPoliciesGet:
    """Test GET /children/{child_id}/policies/{policy_id} endpoint."""

    def test_get_policy_success(self, client, db_session):
        """Parent can get policy details."""
        headers, child_id, parent_id = _create_test_setup(client, db_session, "getpol@example.com")

        policy = Policy(**_create_valid_policy_dict(child_id, parent_id, id="get-pol", name="Get Policy", version=1, is_active=True))
        db_session.add(policy)
        db_session.commit()

        response = client.get(f"/children/{child_id}/policies/{policy.id}", headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert data["id"] == policy.id
        assert data["name"] == "Get Policy"
        assert data["version"] == 1

    def test_get_policy_not_found(self, client, db_session):
        """Non-existent policy returns 404."""
        headers, child_id, _ = _create_test_setup(client, db_session, "getnotfound@example.com")

        response = client.get(f"/children/{child_id}/policies/nonexistent", headers=headers)
        assert response.status_code == 404
        assert "Policy not found" in response.json()["detail"]

    def test_get_policy_other_parent(self, client, db_session):
        """Parent A cannot get policy for Parent B's child."""
        headers_a, child_id_a, parent_id_a = _create_test_setup(client, db_session, "parentAgetpol@example.com")
        policy_a = Policy(**_create_valid_policy_dict(child_id_a, parent_id_a, id="get-a", name="Policy A", version=1, is_active=True))
        db_session.add(policy_a)
        db_session.commit()

        client_b = TestClient(client.app)
        headers_b, child_id_b, _ = _create_test_setup(client_b, db_session, "parentBgetpol@example.com")

        response = client.get(f"/children/{child_id_b}/policies/{policy_a.id}", headers=headers_a)
        assert response.status_code == 404
        assert "Child not found" in response.json()["detail"]


class TestPoliciesCreate:
    """Test POST /children/{child_id}/policies endpoint."""

    def test_create_policy_success(self, client, db_session):
        """Parent can create a new policy."""
        headers, child_id, _ = _create_test_setup(client, db_session, "createpol@example.com")

        response = client.post(f"/children/{child_id}/policies", json={
            "name": "New Policy",
            "weekday_limit_min": 90,
            "weekend_limit_min": 150,
            "group_limits": _default_group_limits(),
            "schedule_matrix": _default_schedule_matrix(),
            "app_rules": _default_app_rules(),
            "blocked_web_categories": _default_blocked_categories(),
            "safe_search_enabled": True
        }, headers=headers)

        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "New Policy"
        assert data["version"] == 1
        assert data["is_active"] is False  # New policies are inactive by default
        assert data["child_id"] == child_id

    def test_create_policy_with_custom_limits(self, client, db_session):
        """Parent can create policy with custom limits."""
        headers, child_id, _ = _create_test_setup(client, db_session, "custompol@example.com")

        response = client.post(f"/children/{child_id}/policies", json={
            "name": "Custom Policy",
            "weekday_limit_min": 60,
            "weekend_limit_min": 120,
            "group_limits": {
                "study_unlimited": False,
                "study_min": 120,
                "games_min": 30,
                "entertainment_min": 30
            },
            "schedule_matrix": _default_schedule_matrix(),
            "app_rules": _default_app_rules(),
            "blocked_web_categories": ["adult", "gambling"],
            "safe_search_enabled": True
        }, headers=headers)

        assert response.status_code == 201
        data = response.json()
        assert data["weekday_limit_min"] == 60

    def test_create_policy_invalid_weekday_limit(self, client, db_session):
        """Weekday limit out of range returns 422."""
        headers, child_id, _ = _create_test_setup(client, db_session, "invalidweek@example.com")

        response = client.post(f"/children/{child_id}/policies", json={
            "name": "Invalid Policy",
            "weekday_limit_min": 10,  # Below minimum 15
            "weekend_limit_min": 150,
            "group_limits": _default_group_limits(),
            "schedule_matrix": _default_schedule_matrix(),
        }, headers=headers)

        assert response.status_code == 422

    def test_create_policy_invalid_weekend_limit(self, client, db_session):
        """Weekend limit out of range returns 422."""
        headers, child_id, _ = _create_test_setup(client, db_session, "invalidweekend@example.com")

        response = client.post(f"/children/{child_id}/policies", json={
            "name": "Invalid Policy",
            "weekday_limit_min": 90,
            "weekend_limit_min": 800,  # Above maximum 720
            "group_limits": _default_group_limits(),
            "schedule_matrix": _default_schedule_matrix(),
        }, headers=headers)

        assert response.status_code == 422

    def test_create_policy_other_parent_child(self, client, db_session):
        """Parent A cannot create policy for Parent B's child."""
        headers_a, child_id_a, _ = _create_test_setup(client, db_session, "parentAcreate@example.com")

        client_b = TestClient(client.app)
        headers_b, child_id_b, _ = _create_test_setup(client_b, db_session, "parentBcreate@example.com")

        response = client.post(f"/children/{child_id_b}/policies", json={
            "name": "Hacked Policy",
            "weekday_limit_min": 90,
            "weekend_limit_min": 150,
            "group_limits": _default_group_limits(),
            "schedule_matrix": _default_schedule_matrix(),
        }, headers=headers_a)

        assert response.status_code == 404
        assert "Child not found" in response.json()["detail"]

    def test_create_policy_unauthenticated(self, client):
        """Unauthenticated request returns 403 (CSRF required)."""
        response = client.post("/children/some-child/policies", json={
            "name": "Policy",
            "weekday_limit_min": 90,
            "weekend_limit_min": 150,
            "group_limits": _default_group_limits(),
            "schedule_matrix": _default_schedule_matrix(),
        }, headers={"Origin": ALLOWED_ORIGIN})

        assert response.status_code == 403
        assert "CSRF token required" in response.json()["detail"]

    def test_create_policy_without_csrf(self, client, db_session):
        """Request without CSRF token returns 403."""
        headers, child_id, _ = _create_test_setup(client, db_session, "createcsrf@example.com")
        client.cookies.pop("ogk_csrf", None)
        headers_no_csrf = {"Origin": ALLOWED_ORIGIN}

        response = client.post(f"/children/{child_id}/policies", json={
            "name": "No CSRF",
            "weekday_limit_min": 90,
            "weekend_limit_min": 150,
            "group_limits": _default_group_limits(),
            "schedule_matrix": _default_schedule_matrix(),
        }, headers=headers_no_csrf)

        assert response.status_code == 403
        assert "CSRF token required" in response.json()["detail"]


class TestPoliciesUpdate:
    """Test PATCH /children/{child_id}/policies/{policy_id} endpoint."""

    def test_update_policy_creates_new_version(self, client, db_session):
        """Updating policy creates new version."""
        headers, child_id, parent_id = _create_test_setup(client, db_session, "updatepol@example.com")

        # Create initial policy
        policy = Policy(**_create_valid_policy_dict(child_id, parent_id, id="update-pol", name="Original", version=1, is_active=False))
        db_session.add(policy)
        db_session.commit()

        # Update policy
        response = client.patch(f"/children/{child_id}/policies/{policy.id}", json={
            "name": "Updated Name",
            "weekday_limit_min": 60
        }, headers=headers)

        assert response.status_code == 200
        data = response.json()
        assert data["name"] == "Updated Name"
        assert data["weekday_limit_min"] == 60
        assert data["version"] == 2  # New version created
        assert data["id"] != policy.id  # New policy ID

        # Original policy should still exist
        original = db_session.get(Policy, policy.id)
        assert original is not None
        assert original.name == "Original"
        assert original.version == 1

    def test_update_policy_partial(self, client, db_session):
        """Partial update works."""
        headers, child_id, parent_id = _create_test_setup(client, db_session, "partialpol@example.com")

        policy = Policy(**_create_valid_policy_dict(child_id, parent_id, id="partial-pol", name="Partial", version=1, is_active=False))
        db_session.add(policy)
        db_session.commit()

        response = client.patch(f"/children/{child_id}/policies/{policy.id}", json={
            "name": "New Name Only"
        }, headers=headers)

        assert response.status_code == 200
        data = response.json()
        assert data["name"] == "New Name Only"
        assert data["weekday_limit_min"] == 90  # unchanged
        assert data["weekend_limit_min"] == 150  # unchanged

    def test_update_policy_other_parent(self, client, db_session):
        """Parent A cannot update Parent B's policy."""
        headers_a, child_id_a, parent_id_a = _create_test_setup(client, db_session, "parentAupdpol@example.com")
        policy_a = Policy(**_create_valid_policy_dict(child_id_a, parent_id_a, id="upd-a", name="Policy A", version=1, is_active=False))
        db_session.add(policy_a)
        db_session.commit()

        client_b = TestClient(client.app)
        headers_b, child_id_b, _ = _create_test_setup(client_b, db_session, "parentBupdpol@example.com")

        response = client.patch(f"/children/{child_id_b}/policies/{policy_a.id}", json={
            "name": "Hacked"
        }, headers=headers_a)

        assert response.status_code == 404
        assert "Child not found" in response.json()["detail"]

    def test_update_policy_not_found(self, client, db_session):
        """Updating non-existent policy returns 404."""
        headers, child_id, _ = _create_test_setup(client, db_session, "updnotfound@example.com")

        response = client.patch(f"/children/{child_id}/policies/nonexistent", json={
            "name": "Updated"
        }, headers=headers)

        assert response.status_code == 404
        assert "Policy not found" in response.json()["detail"]

    def test_update_policy_invalid_limit(self, client, db_session):
        """Invalid limit returns 422."""
        headers, child_id, parent_id = _create_test_setup(client, db_session, "invalidupd@example.com")

        policy = Policy(**_create_valid_policy_dict(child_id, parent_id, id="invalid-upd", name="Invalid", version=1, is_active=False))
        db_session.add(policy)
        db_session.commit()

        response = client.patch(f"/children/{child_id}/policies/{policy.id}", json={
            "weekday_limit_min": 5  # Below minimum
        }, headers=headers)

        assert response.status_code == 422


class TestPoliciesActivate:
    """Test POST /children/{child_id}/policies/{policy_id}/activate endpoint."""

    def test_activate_policy_success(self, client, db_session):
        """Parent can activate a policy."""
        headers, child_id, parent_id = _create_test_setup(client, db_session, "activatepol@example.com")

        # Create two policies
        policy1 = Policy(**_create_valid_policy_dict(child_id, parent_id, id="act-1", name="Policy 1", version=1, is_active=False))
        policy2 = Policy(**_create_valid_policy_dict(child_id, parent_id, id="act-2", name="Policy 2", version=2, is_active=False))
        db_session.add_all([policy1, policy2])
        db_session.commit()

        # Activate policy2
        response = client.post(f"/children/{child_id}/policies/{policy2.id}/activate", headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert data["policy_version"] == 2

        # Verify policy2 is active, policy1 is not
        db_session.refresh(policy1)
        db_session.refresh(policy2)
        assert policy1.is_active is False
        assert policy2.is_active is True

    def test_activate_policy_deactivates_others(self, client, db_session):
        """Activating a policy deactivates the previously active one."""
        headers, child_id, parent_id = _create_test_setup(client, db_session, "activatepol2@example.com")

        policy1 = Policy(**_create_valid_policy_dict(child_id, parent_id, id="actd-1", name="Policy 1", version=1, is_active=True))
        policy2 = Policy(**_create_valid_policy_dict(child_id, parent_id, id="actd-2", name="Policy 2", version=2, is_active=False))
        db_session.add_all([policy1, policy2])
        db_session.commit()

        # Activate policy2
        response = client.post(f"/children/{child_id}/policies/{policy2.id}/activate", headers=headers)
        assert response.status_code == 200

        # Verify only policy2 is active
        db_session.refresh(policy1)
        db_session.refresh(policy2)
        assert policy1.is_active is False
        assert policy2.is_active is True

    def test_activate_policy_not_found(self, client, db_session):
        """Activating non-existent policy returns 404."""
        headers, child_id, _ = _create_test_setup(client, db_session, "actnotfound@example.com")

        response = client.post(f"/children/{child_id}/policies/nonexistent/activate", headers=headers)
        assert response.status_code == 404
        assert "Policy not found" in response.json()["detail"]

    def test_activate_policy_other_parent(self, client, db_session):
        """Parent A cannot activate Parent B's policy."""
        headers_a, child_id_a, parent_id_a = _create_test_setup(client, db_session, "parentAactpol@example.com")
        policy_a = Policy(**_create_valid_policy_dict(child_id_a, parent_id_a, id="actpa", name="Policy A", version=1, is_active=False))
        db_session.add(policy_a)
        db_session.commit()

        client_b = TestClient(client.app)
        headers_b, child_id_b, _ = _create_test_setup(client_b, db_session, "parentBactpol@example.com")

        response = client.post(f"/children/{child_id_b}/policies/{policy_a.id}/activate", headers=headers_a)
        assert response.status_code == 404
        assert "Child not found" in response.json()["detail"]

    def test_activate_policy_unauthenticated(self, client, db_session):
        """Unauthenticated request returns 403 (CSRF required before auth)."""
        headers, child_id, parent_id = _create_test_setup(client, db_session, "actunauth@example.com")

        policy = Policy(**_create_valid_policy_dict(child_id, parent_id, id="unauth-pol", name="UnAuth", version=1, is_active=False))
        db_session.add(policy)
        db_session.commit()

        # Use fresh client without cookies
        fresh_client = TestClient(client.app)
        response = fresh_client.post(f"/children/{child_id}/policies/{policy.id}/activate", headers={"Origin": ALLOWED_ORIGIN})
        assert response.status_code == 403
        assert "CSRF token required" in response.json()["detail"]

    def test_activate_policy_without_csrf(self, client, db_session):
        """Request without CSRF token returns 403."""
        headers, child_id, parent_id = _create_test_setup(client, db_session, "actcsrf@example.com")
        client.cookies.pop("ogk_csrf", None)
        headers_no_csrf = {"Origin": ALLOWED_ORIGIN}

        policy = Policy(**_create_valid_policy_dict(child_id, parent_id, id="csrf-pol", name="CSRF", version=1, is_active=False))
        db_session.add(policy)
        db_session.commit()

        response = client.post(f"/children/{child_id}/policies/{policy.id}/activate", headers=headers_no_csrf)
        assert response.status_code == 403
        assert "CSRF token required" in response.json()["detail"]


class TestPoliciesIntegrity:
    """Test GET /children/{child_id}/policies/{policy_id}/integrity endpoint."""

    def test_get_policy_integrity_success(self, client, db_session):
        """Parent can get policy integrity checksum."""
        headers, child_id, parent_id = _create_test_setup(client, db_session, "integritypol@example.com")

        policy = Policy(**_create_valid_policy_dict(child_id, parent_id, id="int-pol", name="Integrity Policy", version=1, is_active=True))
        db_session.add(policy)
        db_session.commit()

        response = client.get(f"/children/{child_id}/policies/{policy.id}/integrity", headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert data["policy_id"] == policy.id
        assert data["version"] == 1
        assert data["algorithm"] == "SHA-256"
        assert len(data["checksum"]) == 64  # SHA-256 hex

    def test_get_policy_integrity_consistent(self, client, db_session):
        """Same policy always produces same checksum."""
        headers, child_id, parent_id = _create_test_setup(client, db_session, "consistentint@example.com")

        policy = Policy(**_create_valid_policy_dict(child_id, parent_id, id="consistent-pol", name="Consistent", version=1, is_active=True))
        db_session.add(policy)
        db_session.commit()

        response1 = client.get(f"/children/{child_id}/policies/{policy.id}/integrity", headers=headers)
        response2 = client.get(f"/children/{child_id}/policies/{policy.id}/integrity", headers=headers)

        assert response1.json()["checksum"] == response2.json()["checksum"]

    def test_get_policy_integrity_other_parent(self, client, db_session):
        """Parent A cannot get integrity for Parent B's policy."""
        headers_a, child_id_a, parent_id_a = _create_test_setup(client, db_session, "parentAint@example.com")
        policy_a = Policy(**_create_valid_policy_dict(child_id_a, parent_id_a, id="int-a", name="Integrity A", version=1, is_active=True))
        db_session.add(policy_a)
        db_session.commit()

        client_b = TestClient(client.app)
        headers_b, child_id_b, _ = _create_test_setup(client_b, db_session, "parentBint@example.com")

        response = client.get(f"/children/{child_id_b}/policies/{policy_a.id}/integrity", headers=headers_a)
        assert response.status_code == 404
        assert "Child not found" in response.json()["detail"]


class TestPoliciesVersioning:
    """Test policy versioning behavior."""

    def test_version_increments_on_create(self, client, db_session):
        """Each new policy gets incremented version."""
        headers, child_id, _ = _create_test_setup(client, db_session, "versioninc@example.com")

        # Create first policy
        resp1 = client.post(f"/children/{child_id}/policies", json={
            "name": "Policy 1",
            "weekday_limit_min": 90,
            "weekend_limit_min": 150,
            "group_limits": _default_group_limits(),
            "schedule_matrix": _default_schedule_matrix(),
        }, headers=headers)
        assert resp1.json()["version"] == 1

        # Create second policy
        resp2 = client.post(f"/children/{child_id}/policies", json={
            "name": "Policy 2",
            "weekday_limit_min": 90,
            "weekend_limit_min": 150,
            "group_limits": _default_group_limits(),
            "schedule_matrix": _default_schedule_matrix(),
        }, headers=headers)
        assert resp2.json()["version"] == 2

        # Create third policy
        resp3 = client.post(f"/children/{child_id}/policies", json={
            "name": "Policy 3",
            "weekday_limit_min": 90,
            "weekend_limit_min": 150,
            "group_limits": _default_group_limits(),
            "schedule_matrix": _default_schedule_matrix(),
        }, headers=headers)
        assert resp3.json()["version"] == 3

    def test_version_increments_on_update(self, client, db_session):
        """Each update creates new version."""
        headers, child_id, parent_id = _create_test_setup(client, db_session, "verupd@example.com")

        # Create initial policy
        policy = Policy(**_create_valid_policy_dict(child_id, parent_id, id="ver-pol", name="Versioned", version=1, is_active=False))
        db_session.add(policy)
        db_session.commit()

        # Update 1
        resp1 = client.patch(f"/children/{child_id}/policies/{policy.id}", json={
            "name": "Update 1"
        }, headers=headers)
        assert resp1.json()["version"] == 2

        # Update 2
        resp2 = client.patch(f"/children/{child_id}/policies/{resp1.json()['id']}", json={
            "name": "Update 2"
        }, headers=headers)
        assert resp2.json()["version"] == 3

        # Update 3
        resp3 = client.patch(f"/children/{child_id}/policies/{resp2.json()['id']}", json={
            "name": "Update 3"
        }, headers=headers)
        assert resp3.json()["version"] == 4

    def test_only_one_active_policy_per_child(self, client, db_session):
        """Database constraint enforces only one active policy per child."""
        headers, child_id, parent_id = _create_test_setup(client, db_session, "oneactive@example.com")

        policy1 = Policy(**_create_valid_policy_dict(child_id, parent_id, id="oa-1", name="Policy 1", version=1, is_active=True))
        policy2 = Policy(**_create_valid_policy_dict(child_id, parent_id, id="oa-2", name="Policy 2", version=2, is_active=True))
        db_session.add(policy1)
        db_session.commit()

        # Adding second active policy should fail
        db_session.add(policy2)
        with pytest.raises(Exception):
            db_session.commit()


class TestPoliciesScheduleMatrix:
    """Test schedule matrix validation."""

    def test_valid_7x48_matrix(self, client, db_session):
        """Valid 7x48 matrix is accepted."""
        headers, child_id, _ = _create_test_setup(client, db_session, "matrixvalid@example.com")

        # Create a valid 7x48 matrix (all 1s for simplicity)
        matrix = [[1] * 48 for _ in range(7)]

        response = client.post(f"/children/{child_id}/policies", json={
            "name": "Matrix Policy",
            "weekday_limit_min": 90,
            "weekend_limit_min": 150,
            "group_limits": _default_group_limits(),
            "schedule_matrix": matrix,
        }, headers=headers)

        assert response.status_code == 201
        data = response.json()
        assert data["schedule_matrix"] == matrix

    def test_invalid_matrix_dimensions(self, client, db_session):
        """Invalid matrix dimensions rejected."""
        headers, child_id, _ = _create_test_setup(client, db_session, "matrixinvalid@example.com")

        # 6 rows instead of 7
        matrix = [[1] * 48 for _ in range(6)]

        response = client.post(f"/children/{child_id}/policies", json={
            "name": "Bad Matrix",
            "weekday_limit_min": 90,
            "weekend_limit_min": 150,
            "group_limits": _default_group_limits(),
            "schedule_matrix": matrix,
        }, headers=headers)

        assert response.status_code == 422

    def test_invalid_matrix_values(self, client, db_session):
        """Matrix with values other than 0/1 rejected."""
        headers, child_id, _ = _create_test_setup(client, db_session, "matrixvals@example.com")

        matrix = [[1] * 48 for _ in range(7)]
        matrix[0][0] = 2  # Invalid value

        response = client.post(f"/children/{child_id}/policies", json={
            "name": "Bad Values",
            "weekday_limit_min": 90,
            "weekend_limit_min": 150,
            "group_limits": _default_group_limits(),
            "schedule_matrix": matrix,
        }, headers=headers)

        assert response.status_code == 422


class TestPoliciesAppRules:
    """Test app rules validation."""

    def test_valid_app_rule(self, client, db_session):
        """Valid app rule is accepted."""
        headers, child_id, _ = _create_test_setup(client, db_session, "apprulevalid@example.com")

        app_rules = [{
            "id": "rule-1",
            "name": "Chrome",
            "process_name": "chrome.exe",
            "sha256": "a" * 64,
            "group": "study",
            "blocked": False
        }]

        response = client.post(f"/children/{child_id}/policies", json={
            "name": "App Rule Policy",
            "weekday_limit_min": 90,
            "weekend_limit_min": 150,
            "group_limits": _default_group_limits(),
            "schedule_matrix": _default_schedule_matrix(),
            "app_rules": app_rules,
        }, headers=headers)

        assert response.status_code == 201
        data = response.json()
        assert len(data["app_rules"]) == 1
        assert data["app_rules"][0]["name"] == "Chrome"

    def test_invalid_sha256(self, client, db_session):
        """Invalid SHA256 rejected."""
        headers, child_id, _ = _create_test_setup(client, db_session, "apprulesha@example.com")

        app_rules = [{
            "id": "rule-1",
            "name": "Chrome",
            "process_name": "chrome.exe",
            "sha256": "invalid",
            "group": "study",
            "blocked": False
        }]

        response = client.post(f"/children/{child_id}/policies", json={
            "name": "Bad SHA",
            "weekday_limit_min": 90,
            "weekend_limit_min": 150,
            "group_limits": _default_group_limits(),
            "schedule_matrix": _default_schedule_matrix(),
            "app_rules": app_rules,
        }, headers=headers)

        assert response.status_code == 422

    def test_invalid_group(self, client, db_session):
        """Invalid group rejected."""
        headers, child_id, _ = _create_test_setup(client, db_session, "apprulegroup@example.com")

        app_rules = [{
            "id": "rule-1",
            "name": "Chrome",
            "process_name": "chrome.exe",
            "sha256": "a" * 64,
            "group": "invalid_group",
            "blocked": False
        }]

        response = client.post(f"/children/{child_id}/policies", json={
            "name": "Bad Group",
            "weekday_limit_min": 90,
            "weekend_limit_min": 150,
            "group_limits": _default_group_limits(),
            "schedule_matrix": _default_schedule_matrix(),
            "app_rules": app_rules,
        }, headers=headers)

        assert response.status_code == 422


class TestPoliciesBlockedCategories:
    """Test blocked web categories validation."""

    def test_valid_categories(self, client, db_session):
        """Valid categories accepted."""
        headers, child_id, _ = _create_test_setup(client, db_session, "catvalid@example.com")

        categories = ["adult", "gambling", "social_media"]

        response = client.post(f"/children/{child_id}/policies", json={
            "name": "Categories Policy",
            "weekday_limit_min": 90,
            "weekend_limit_min": 150,
            "group_limits": _default_group_limits(),
            "schedule_matrix": _default_schedule_matrix(),
            "blocked_web_categories": categories,
        }, headers=headers)

        assert response.status_code == 201
        data = response.json()
        assert set(data["blocked_web_categories"]) == set(categories)

    def test_duplicate_categories_rejected(self, client, db_session):
        """Duplicate categories rejected."""
        headers, child_id, _ = _create_test_setup(client, db_session, "catdup@example.com")

        categories = ["adult", "adult"]  # Duplicate

        response = client.post(f"/children/{child_id}/policies", json={
            "name": "Duplicate Cats",
            "weekday_limit_min": 90,
            "weekend_limit_min": 150,
            "group_limits": _default_group_limits(),
            "schedule_matrix": _default_schedule_matrix(),
            "blocked_web_categories": categories,
        }, headers=headers)

        assert response.status_code == 422

    def test_url_in_categories_rejected(self, client, db_session):
        """URL-like strings in categories rejected."""
        headers, child_id, _ = _create_test_setup(client, db_session, "caturlexample@example.com")

        categories = ["https://adult.com"]  # URL, not category ID

        response = client.post(f"/children/{child_id}/policies", json={
            "name": "URL in Cats",
            "weekday_limit_min": 90,
            "weekend_limit_min": 150,
            "group_limits": _default_group_limits(),
            "schedule_matrix": _default_schedule_matrix(),
            "blocked_web_categories": categories,
        }, headers=headers)

        assert response.status_code == 422

