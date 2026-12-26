"""Tests for Children CRUD API endpoints."""

import pytest
from fastapi.testclient import TestClient

from backend.app.models import Parent, Child
from backend.app.services.auth import hash_password, create_session
from backend.app.core.config import SESSION_COOKIE_NAME, CSRF_COOKIE_NAME
from backend.app.core.crypto import decrypt_sensitive

ALLOWED_ORIGIN = "http://localhost:5173"


def _get_csrf_token(client: TestClient) -> str:
    """Extract CSRF token from client cookies."""
    return client.cookies.get(CSRF_COOKIE_NAME, "")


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


class TestChildrenCreate:
    """Test POST /children endpoint."""

    def test_create_child_success(self, client, db_session):
        """Parent can create a child successfully."""
        # Register and login
        client.post("/auth/register", json={
            "full_name": "Create Test Parent",
            "email": "createparent@example.com",
            "password": "CreatePass123",
            "confirm_password": "CreatePass123",
            "consent_accepted": True,
        }, headers={"Origin": ALLOWED_ORIGIN})

        headers = _auth_headers(client)

        # Create child
        response = client.post("/children", json={
            "name": "Test Child",
            "age": 10,
        }, headers=headers)

        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "Test Child"
        assert data["age"] == 10
        assert data["parent_id"] is not None
        assert data["id"] is not None
        assert data["bonus_today_min"] == 0
        assert "created_at" in data
        assert "updated_at" in data

        # Verify in database
        child = db_session.get(Child, data["id"])
        assert child is not None
        # Task A: name/age are AES-GCM encrypted at rest; plaintext must NOT be stored.
        assert child.name_encrypted is not None
        assert decrypt_sensitive(child.name_encrypted) == "Test Child"
        assert child.age_encrypted is not None
        assert int(decrypt_sensitive(child.age_encrypted)) == 10
        assert child.name is None
        assert child.age is None
        assert child.parent_id == data["parent_id"]

    def test_create_child_without_age(self, client):
        """Creating child without age is allowed (optional)."""
        client.post("/auth/register", json={
            "full_name": "No Age Parent",
            "email": "noageparent@example.com",
            "password": "NoAgePass123",
            "confirm_password": "NoAgePass123",
            "consent_accepted": True,
        }, headers={"Origin": ALLOWED_ORIGIN})

        headers = _auth_headers(client)
        response = client.post("/children", json={
            "name": "Child No Age",
        }, headers=headers)

        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "Child No Age"
        assert data["age"] is None

    def test_create_child_invalid_name_empty(self, client):
        """Empty name returns 422."""
        client.post("/auth/register", json={
            "full_name": "Empty Name Parent",
            "email": "emptyname@example.com",
            "password": "EmptyPass123",
            "confirm_password": "EmptyPass123",
            "consent_accepted": True,
        }, headers={"Origin": ALLOWED_ORIGIN})

        headers = _auth_headers(client)
        response = client.post("/children", json={
            "name": "",
            "age": 10,
        }, headers=headers)

        assert response.status_code == 422

    def test_create_child_invalid_name_too_long(self, client):
        """Name too long returns 422."""
        client.post("/auth/register", json={
            "full_name": "Long Name Parent",
            "email": "longname@example.com",
            "password": "LongPass123",
            "confirm_password": "LongPass123",
            "consent_accepted": True,
        }, headers={"Origin": ALLOWED_ORIGIN})

        headers = _auth_headers(client)
        response = client.post("/children", json={
            "name": "A" * 101,
            "age": 10,
        }, headers=headers)

        assert response.status_code == 422

    def test_create_child_invalid_age_below_min(self, client):
        """Age below 1 returns 422."""
        client.post("/auth/register", json={
            "full_name": "Invalid Age Parent",
            "email": "invalidage@example.com",
            "password": "InvalidPass123",
            "confirm_password": "InvalidPass123",
            "consent_accepted": True,
        }, headers={"Origin": ALLOWED_ORIGIN})

        headers = _auth_headers(client)
        response = client.post("/children", json={
            "name": "Invalid Age Child",
            "age": 0,
        }, headers=headers)

        assert response.status_code == 422

    def test_create_child_invalid_age_above_max(self, client):
        """Age above 18 returns 422."""
        client.post("/auth/register", json={
            "full_name": "Invalid Age Parent 2",
            "email": "invalidage2@example.com",
            "password": "InvalidPass123",
            "confirm_password": "InvalidPass123",
            "consent_accepted": True,
        }, headers={"Origin": ALLOWED_ORIGIN})

        headers = _auth_headers(client)
        response = client.post("/children", json={
            "name": "Invalid Age Child 2",
            "age": 19,
        }, headers=headers)

        assert response.status_code == 422

    def test_create_child_unauthenticated(self, client):
        """Unauthenticated request returns 403 (CSRF required before auth)."""
        response = client.post("/children", json={
            "name": "Unauth Child",
            "age": 10,
        }, headers={"Origin": ALLOWED_ORIGIN})

        assert response.status_code == 403
        assert "CSRF token required" in response.json()["detail"]

    def test_create_child_without_csrf(self, client):
        """Request without CSRF token returns 403."""
        # Register and login
        client.post("/auth/register", json={
            "full_name": "CSRF Test Parent",
            "email": "csrfparent@example.com",
            "password": "CSRFPass123",
            "confirm_password": "CSRFPass123",
            "consent_accepted": True,
        }, headers={"Origin": ALLOWED_ORIGIN})

        # Clear CSRF cookie
        client.cookies.pop(CSRF_COOKIE_NAME, None)

        headers = {"Origin": ALLOWED_ORIGIN}
        response = client.post("/children", json={
            "name": "No CSRF Child",
            "age": 10,
        }, headers=headers)

        assert response.status_code == 403
        assert "CSRF token required" in response.json()["detail"]


class TestChildrenList:
    """Test GET /children endpoint."""

    def test_list_children_success(self, client, db_session):
        """Parent can list their children."""
        # Register and login
        client.post("/auth/register", json={
            "full_name": "List Test Parent",
            "email": "listparent@example.com",
            "password": "ListPass123",
            "confirm_password": "ListPass123",
            "consent_accepted": True,
        }, headers={"Origin": ALLOWED_ORIGIN})

        headers = _auth_headers(client)

        # Create a few children
        client.post("/children", json={"name": "Child 1", "age": 5}, headers=headers)
        client.post("/children", json={"name": "Child 2", "age": 8}, headers=headers)
        client.post("/children", json={"name": "Child 3", "age": 12}, headers=headers)

        # List children
        response = client.get("/children", headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert "children" in data
        assert len(data["children"]) == 3
        # Should be ordered by created_at desc (newest first)
        assert data["children"][0]["name"] == "Child 3"
        assert data["children"][1]["name"] == "Child 2"
        assert data["children"][2]["name"] == "Child 1"

    def test_list_children_empty(self, client):
        """Parent with no children gets empty list."""
        client.post("/auth/register", json={
            "full_name": "Empty List Parent",
            "email": "emptylist@example.com",
            "password": "EmptyListPass123",
            "confirm_password": "EmptyListPass123",
            "consent_accepted": True,
        }, headers={"Origin": ALLOWED_ORIGIN})

        headers = _auth_headers(client)
        response = client.get("/children", headers=headers)

        assert response.status_code == 200
        data = response.json()
        assert data["children"] == []

    def test_list_children_unauthenticated(self, client):
        """Unauthenticated request returns 401."""
        response = client.get("/children", headers={"Origin": ALLOWED_ORIGIN})
        assert response.status_code == 401

    def test_list_children_isolated_between_parents(self, client, db_session):
        """Parent A cannot see Parent B's children."""
        # Parent A
        client.post("/auth/register", json={
            "full_name": "Parent A",
            "email": "parentA@example.com",
            "password": "ParentAPass123",
            "confirm_password": "ParentAPass123",
            "consent_accepted": True,
        }, headers={"Origin": ALLOWED_ORIGIN})
        headers_a = _auth_headers(client)
        client.post("/children", json={"name": "Child A1", "age": 5}, headers=headers_a)

        # Parent B (new client)
        client_b = TestClient(client.app)
        client_b.post("/auth/register", json={
            "full_name": "Parent B",
            "email": "parentB@example.com",
            "password": "ParentBPass123",
            "confirm_password": "ParentBPass123",
            "consent_accepted": True,
        }, headers={"Origin": ALLOWED_ORIGIN})
        headers_b = _auth_headers(client_b)
        client_b.post("/children", json={"name": "Child B1", "age": 7}, headers=headers_b)

        # Parent A lists - should only see their own
        response_a = client.get("/children", headers=headers_a)
        assert response_a.status_code == 200
        children_a = response_a.json()["children"]
        assert len(children_a) == 1
        assert children_a[0]["name"] == "Child A1"

        # Parent B lists - should only see their own
        response_b = client_b.get("/children", headers=headers_b)
        assert response_b.status_code == 200
        children_b = response_b.json()["children"]
        assert len(children_b) == 1
        assert children_b[0]["name"] == "Child B1"


class TestChildrenGet:
    """Test GET /children/{child_id} endpoint."""

    def test_get_child_success(self, client, db_session):
        """Parent can get their own child details."""
        client.post("/auth/register", json={
            "full_name": "Get Test Parent",
            "email": "getparent@example.com",
            "password": "GetPass123",
            "confirm_password": "GetPass123",
            "consent_accepted": True,
        }, headers={"Origin": ALLOWED_ORIGIN})

        headers = _auth_headers(client)
        create_resp = client.post("/children", json={"name": "Get Child", "age": 10}, headers=headers)
        child_id = create_resp.json()["id"]

        response = client.get(f"/children/{child_id}", headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert data["id"] == child_id
        assert data["name"] == "Get Child"
        assert data["age"] == 10

    def test_get_child_not_found(self, client):
        """Getting non-existent child returns 404."""
        client.post("/auth/register", json={
            "full_name": "Not Found Parent",
            "email": "notfoundparent@example.com",
            "password": "NotFoundPass123",
            "confirm_password": "NotFoundPass123",
            "consent_accepted": True,
        }, headers={"Origin": ALLOWED_ORIGIN})

        headers = _auth_headers(client)
        response = client.get("/children/nonexistent-child-id", headers=headers)

        assert response.status_code == 404
        assert "Child not found" in response.json()["detail"]

    def test_get_other_parent_child_returns_404(self, client, db_session):
        """Parent A cannot get Parent B's child (returns 404, not 403)."""
        # Parent A
        client.post("/auth/register", json={
            "full_name": "Parent A Get",
            "email": "parentAget@example.com",
            "password": "ParentAPass123",
            "confirm_password": "ParentAPass123",
            "consent_accepted": True,
        }, headers={"Origin": ALLOWED_ORIGIN})
        headers_a = _auth_headers(client)
        create_resp = client.post("/children", json={"name": "Child A", "age": 5}, headers=headers_a)
        child_id_a = create_resp.json()["id"]

        # Parent B
        client_b = TestClient(client.app)
        client_b.post("/auth/register", json={
            "full_name": "Parent B Get",
            "email": "parentBget@example.com",
            "password": "ParentBPass123",
            "confirm_password": "ParentBPass123",
            "consent_accepted": True,
        }, headers={"Origin": ALLOWED_ORIGIN})
        headers_b = _auth_headers(client_b)

        # Parent B tries to access Parent A's child
        response = client_b.get(f"/children/{child_id_a}", headers=headers_b)
        assert response.status_code == 404
        assert "Child not found" in response.json()["detail"]

    def test_get_child_unauthenticated(self, client):
        """Unauthenticated request returns 401."""
        response = client.get("/children/some-child-id", headers={"Origin": ALLOWED_ORIGIN})
        assert response.status_code == 401


class TestChildrenUpdate:
    """Test PATCH /children/{child_id} endpoint."""

    def test_update_child_name_success(self, client, db_session):
        """Parent can update their child's name."""
        client.post("/auth/register", json={
            "full_name": "Update Test Parent",
            "email": "updateparent@example.com",
            "password": "UpdatePass123",
            "confirm_password": "UpdatePass123",
            "consent_accepted": True,
        }, headers={"Origin": ALLOWED_ORIGIN})

        headers = _auth_headers(client)
        create_resp = client.post("/children", json={"name": "Original Name", "age": 10}, headers=headers)
        child_id = create_resp.json()["id"]

        response = client.patch(f"/children/{child_id}", json={
            "name": "Updated Name"
        }, headers=headers)

        assert response.status_code == 200
        data = response.json()
        assert data["name"] == "Updated Name"
        assert data["age"] == 10  # unchanged

        # Verify in database
        db_session.refresh(db_session.get(Child, child_id))
        child = db_session.get(Child, child_id)
        # Task A: updated name is encrypted at rest; plaintext must NOT be stored.
        assert child.name_encrypted is not None
        assert decrypt_sensitive(child.name_encrypted) == "Updated Name"
        assert child.name is None
        # Age unchanged and still encrypted with original value
        assert child.age_encrypted is not None
        assert int(decrypt_sensitive(child.age_encrypted)) == 10

    def test_update_child_age_success(self, client):
        """Parent can update their child's age."""
        client.post("/auth/register", json={
            "full_name": "Update Age Parent",
            "email": "updateageparent@example.com",
            "password": "UpdateAgePass123",
            "confirm_password": "UpdateAgePass123",
            "consent_accepted": True,
        }, headers={"Origin": ALLOWED_ORIGIN})

        headers = _auth_headers(client)
        create_resp = client.post("/children", json={"name": "Age Child", "age": 5}, headers=headers)
        child_id = create_resp.json()["id"]

        response = client.patch(f"/children/{child_id}", json={
            "age": 12
        }, headers=headers)

        assert response.status_code == 200
        data = response.json()
        assert data["name"] == "Age Child"  # unchanged
        assert data["age"] == 12

    def test_update_child_both_fields(self, client):
        """Parent can update both name and age."""
        client.post("/auth/register", json={
            "full_name": "Update Both Parent",
            "email": "updatebothparent@example.com",
            "password": "UpdateBothPass123",
            "confirm_password": "UpdateBothPass123",
            "consent_accepted": True,
        }, headers={"Origin": ALLOWED_ORIGIN})

        headers = _auth_headers(client)
        create_resp = client.post("/children", json={"name": "Original", "age": 5}, headers=headers)
        child_id = create_resp.json()["id"]

        response = client.patch(f"/children/{child_id}", json={
            "name": "Updated",
            "age": 15
        }, headers=headers)

        assert response.status_code == 200
        data = response.json()
        assert data["name"] == "Updated"
        assert data["age"] == 15

    def test_update_child_partial_empty_body(self, client):
        """Empty update body returns 200 (no changes)."""
        client.post("/auth/register", json={
            "full_name": "Empty Update Parent",
            "email": "emptyupdate@example.com",
            "password": "EmptyUpdatePass123",
            "confirm_password": "EmptyUpdatePass123",
            "consent_accepted": True,
        }, headers={"Origin": ALLOWED_ORIGIN})

        headers = _auth_headers(client)
        create_resp = client.post("/children", json={"name": "No Change", "age": 8}, headers=headers)
        child_id = create_resp.json()["id"]

        response = client.patch(f"/children/{child_id}", json={}, headers=headers)

        assert response.status_code == 200
        data = response.json()
        assert data["name"] == "No Change"
        assert data["age"] == 8

    def test_update_other_parent_child_returns_404(self, client, db_session):
        """Parent A cannot update Parent B's child."""
        # Parent A
        client.post("/auth/register", json={
            "full_name": "Parent A Update",
            "email": "parentAupdate@example.com",
            "password": "ParentAPass123",
            "confirm_password": "ParentAPass123",
            "consent_accepted": True,
        }, headers={"Origin": ALLOWED_ORIGIN})
        headers_a = _auth_headers(client)
        create_resp = client.post("/children", json={"name": "Child A", "age": 5}, headers=headers_a)
        child_id_a = create_resp.json()["id"]

        # Parent B
        client_b = TestClient(client.app)
        client_b.post("/auth/register", json={
            "full_name": "Parent B Update",
            "email": "parentBupdate@example.com",
            "password": "ParentBPass123",
            "confirm_password": "ParentBPass123",
            "consent_accepted": True,
        }, headers={"Origin": ALLOWED_ORIGIN})
        headers_b = _auth_headers(client_b)

        # Parent B tries to update Parent A's child
        response = client_b.patch(f"/children/{child_id_a}", json={"name": "Hacked"}, headers=headers_b)
        assert response.status_code == 404
        assert "Child not found" in response.json()["detail"]

    def test_update_child_invalid_name(self, client):
        """Invalid name returns 422."""
        client.post("/auth/register", json={
            "full_name": "Invalid Update Parent",
            "email": "invalidupdate@example.com",
            "password": "InvalidUpdatePass123",
            "confirm_password": "InvalidUpdatePass123",
            "consent_accepted": True,
        }, headers={"Origin": ALLOWED_ORIGIN})

        headers = _auth_headers(client)
        create_resp = client.post("/children", json={"name": "Valid", "age": 10}, headers=headers)
        child_id = create_resp.json()["id"]

        response = client.patch(f"/children/{child_id}", json={"name": ""}, headers=headers)
        assert response.status_code == 422

    def test_update_child_invalid_age(self, client):
        """Invalid age returns 422."""
        client.post("/auth/register", json={
            "full_name": "Invalid Age Update Parent",
            "email": "invalidageupdate@example.com",
            "password": "InvalidAgeUpdatePass123",
            "confirm_password": "InvalidAgeUpdatePass123",
            "consent_accepted": True,
        }, headers={"Origin": ALLOWED_ORIGIN})

        headers = _auth_headers(client)
        create_resp = client.post("/children", json={"name": "Valid", "age": 10}, headers=headers)
        child_id = create_resp.json()["id"]

        response = client.patch(f"/children/{child_id}", json={"age": 0}, headers=headers)
        assert response.status_code == 422

    def test_update_child_unauthenticated(self, client):
        """Unauthenticated request returns 403 (CSRF required before auth)."""
        response = client.patch("/children/some-id", json={"name": "Test"}, headers={"Origin": ALLOWED_ORIGIN})
        assert response.status_code == 403
        assert "CSRF token required" in response.json()["detail"]


class TestChildrenDelete:
    """Test DELETE /children/{child_id} endpoint."""

    def test_delete_child_success(self, client, db_session):
        """Parent can delete their own child."""
        client.post("/auth/register", json={
            "full_name": "Delete Test Parent",
            "email": "deleteparent@example.com",
            "password": "DeletePass123",
            "confirm_password": "DeletePass123",
            "consent_accepted": True,
        }, headers={"Origin": ALLOWED_ORIGIN})

        headers = _auth_headers(client)
        create_resp = client.post("/children", json={"name": "To Delete", "age": 10}, headers=headers)
        child_id = create_resp.json()["id"]

        response = client.delete(f"/children/{child_id}", headers=headers)

        assert response.status_code == 204

        # Verify child is deleted from database
        child = db_session.get(Child, child_id)
        assert child is None

    def test_delete_child_cascades_related_data(self, client, db_session):
        """Deleting child cascades to devices, policies, events, etc."""
        from backend.app.models import Device, Policy, Event, PairingCode, AccessRequest
        from backend.app.models.types import utc_now

        client.post("/auth/register", json={
            "full_name": "Cascade Delete Parent",
            "email": "cascadeparent@example.com",
            "password": "CascadePass123",
            "confirm_password": "CascadePass123",
            "consent_accepted": True,
        }, headers={"Origin": ALLOWED_ORIGIN})

        headers = _auth_headers(client)
        create_resp = client.post("/children", json={"name": "Cascade Child", "age": 10}, headers=headers)
        child_id = create_resp.json()["id"]

        # Add related data
        device = Device(id="test-device", child_id=child_id, name="Test Device", device_token_hash="hash")
        policy = Policy(id="test-policy", child_id=child_id, name="Test Policy", version=1, is_active=True)
        event = Event(ts=utc_now(), device_id="test-device", child_id=child_id, type="app_start", subject="Chrome", duration_sec=0, policy_id="test-policy")
        pairing_code = PairingCode(id=1, parent_id=create_resp.json()["parent_id"], child_id=child_id, code_hash="hash", device_name="Test", expires_at=utc_now())
        access_request = AccessRequest(id="test-request", child_id=child_id, device_id="test-device", request_type="extra_time", requested_value="+15", reason="need more time")

        db_session.add_all([device, policy, event, pairing_code, access_request])
        db_session.commit()

        # Delete child
        response = client.delete(f"/children/{child_id}", headers=headers)
        assert response.status_code == 204

        # Verify all related data is deleted
        assert db_session.get(Child, child_id) is None
        assert db_session.get(Device, "test-device") is None
        assert db_session.get(Policy, "test-policy") is None
        assert db_session.get(Event, event.id) is None
        assert db_session.get(PairingCode, 1) is None
        assert db_session.get(AccessRequest, "test-request") is None

    def test_delete_other_parent_child_returns_404(self, client, db_session):
        """Parent A cannot delete Parent B's child."""
        # Parent A
        client.post("/auth/register", json={
            "full_name": "Parent A Delete",
            "email": "parentAdelete@example.com",
            "password": "ParentAPass123",
            "confirm_password": "ParentAPass123",
            "consent_accepted": True,
        }, headers={"Origin": ALLOWED_ORIGIN})
        headers_a = _auth_headers(client)
        create_resp = client.post("/children", json={"name": "Child A", "age": 5}, headers=headers_a)
        child_id_a = create_resp.json()["id"]

        # Parent B
        client_b = TestClient(client.app)
        client_b.post("/auth/register", json={
            "full_name": "Parent B Delete",
            "email": "parentBdelete@example.com",
            "password": "ParentBPass123",
            "confirm_password": "ParentBPass123",
            "consent_accepted": True,
        }, headers={"Origin": ALLOWED_ORIGIN})
        headers_b = _auth_headers(client_b)

        # Parent B tries to delete Parent A's child
        response = client_b.delete(f"/children/{child_id_a}", headers=headers_b)
        assert response.status_code == 404
        assert "Child not found" in response.json()["detail"]

        # Verify child still exists
        child = db_session.get(Child, child_id_a)
        assert child is not None

    def test_delete_nonexistent_child_returns_404(self, client):
        """Deleting non-existent child returns 404."""
        client.post("/auth/register", json={
            "full_name": "Delete Not Found Parent",
            "email": "deletenotfound@example.com",
            "password": "DeleteNotFoundPass123",
            "confirm_password": "DeleteNotFoundPass123",
            "consent_accepted": True,
        }, headers={"Origin": ALLOWED_ORIGIN})

        headers = _auth_headers(client)
        response = client.delete("/children/nonexistent-child-id", headers=headers)

        assert response.status_code == 404
        assert "Child not found" in response.json()["detail"]

    def test_delete_child_unauthenticated(self, client):
        """Unauthenticated request returns 403 (CSRF required before auth)."""
        response = client.delete("/children/some-id", headers={"Origin": ALLOWED_ORIGIN})
        assert response.status_code == 403
        assert "CSRF token required" in response.json()["detail"]


class TestChildrenOwnership:
    """Test ownership validation across all endpoints."""

    def test_parent_cannot_see_other_children_in_list(self, client, db_session):
        """List endpoint only returns own children."""
        # Parent A
        client.post("/auth/register", json={
            "full_name": "Parent A List",
            "email": "parentAlist@example.com",
            "password": "ParentAPass123",
            "confirm_password": "ParentAPass123",
            "consent_accepted": True,
        }, headers={"Origin": ALLOWED_ORIGIN})
        headers_a = _auth_headers(client)
        client.post("/children", json={"name": "Child A1", "age": 5}, headers=headers_a)
        client.post("/children", json={"name": "Child A2", "age": 7}, headers=headers_a)

        # Parent B
        client_b = TestClient(client.app)
        client_b.post("/auth/register", json={
            "full_name": "Parent B List",
            "email": "parentBlist@example.com",
            "password": "ParentBPass123",
            "confirm_password": "ParentBPass123",
            "consent_accepted": True,
        }, headers={"Origin": ALLOWED_ORIGIN})
        headers_b = _auth_headers(client_b)
        client_b.post("/children", json={"name": "Child B1", "age": 10}, headers=headers_b)

        # Parent A lists - only sees 2 children
        response_a = client.get("/children", headers=headers_a)
        assert len(response_a.json()["children"]) == 2

        # Parent B lists - only sees 1 child
        response_b = client_b.get("/children", headers=headers_b)
        assert len(response_b.json()["children"]) == 1

    def test_manipulated_child_id_rejected(self, client, db_session):
        """Manipulated child_id in URL is rejected with 404."""
        # Parent A
        client.post("/auth/register", json={
            "full_name": "Parent A Manip",
            "email": "parentAmanip@example.com",
            "password": "ParentAPass123",
            "confirm_password": "ParentAPass123",
            "consent_accepted": True,
        }, headers={"Origin": ALLOWED_ORIGIN})
        headers_a = _auth_headers(client)
        create_resp = client.post("/children", json={"name": "Child A", "age": 5}, headers=headers_a)
        child_id_a = create_resp.json()["id"]

        # Parent B
        client_b = TestClient(client.app)
        client_b.post("/auth/register", json={
            "full_name": "Parent B Manip",
            "email": "parentBmanip@example.com",
            "password": "ParentBPass123",
            "confirm_password": "ParentBPass123",
            "consent_accepted": True,
        }, headers={"Origin": ALLOWED_ORIGIN})
        headers_b = _auth_headers(client_b)

        # Parent B tries to manipulate child_id to access Parent A's child
        for endpoint in ["/children/{child_id}", "/children/{child_id}"]:
            for method in ["get", "patch", "delete"]:
                if method == "get":
                    resp = client_b.get(f"/children/{child_id_a}", headers=headers_b)
                elif method == "patch":
                    resp = client_b.patch(f"/children/{child_id_a}", json={"name": "Hacked"}, headers=headers_b)
                elif method == "delete":
                    resp = client_b.delete(f"/children/{child_id_a}", headers=headers_b)
                assert resp.status_code == 404
                assert "Child not found" in resp.json()["detail"]
