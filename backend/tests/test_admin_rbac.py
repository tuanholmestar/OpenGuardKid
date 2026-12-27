"""Admin RBAC audit tests.

There are no Admin-only routes in the current API. These tests therefore focus
on what the requirements actually demand: public/provisioning role escalation
must be impossible, and any existing Admin account remains owner-scoped without
a bypass across parents or other admins.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from backend.app.core.config import CSRF_COOKIE_NAME
from backend.app.main import app
from backend.app.models import Child, Device, Parent
from backend.app.services.auth import hash_password

ALLOWED_ORIGIN = "http://localhost:5173"
PASSWORD = "Password1234"


def _register(client, email, password=PASSWORD, full_name="Parent"):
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


def _create_child(client, headers, name):
    response = client.post("/children", json={"name": name, "age": 10}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _create_device(db_session, child_id, name):
    device = Device(
        id=f"device-{name.lower().replace(' ', '-')}",
        child_id=child_id,
        name=name,
        device_token_hash=f"token-{name}",
    )
    db_session.add(device)
    db_session.commit()
    db_session.refresh(device)
    return device


def _seed_account(db_session, prefix, email, full_name, role, child_name, device_name):
    parent = Parent(
        id=f"{prefix}-parent",
        email=email,
        password_hash=hash_password(PASSWORD),
        full_name=full_name,
        role=role,
        is_active=True,
    )
    db_session.add(parent)
    db_session.flush()

    child = Child(id=f"{prefix}-child", parent_id=parent.id, name=child_name, age=12)
    db_session.add(child)
    db_session.flush()

    device = Device(
        id=f"{prefix}-device",
        child_id=child.id,
        name=device_name,
        device_token_hash=f"token-{prefix}",
    )
    db_session.add(device)
    db_session.commit()
    db_session.refresh(parent)
    return parent, child, device


def _login(client, email, password=PASSWORD):
    response = client.post(
        "/auth/login",
        json={"email": email, "password": password},
        headers={"Origin": ALLOWED_ORIGIN},
    )
    assert response.status_code == 200, response.text
    return response.json()["user"]["id"]


def _provision_and_login(parent_client, headers, child_id, email, password=PASSWORD):
    response = parent_client.post(
        f"/children/{child_id}/child-view",
        json={"email": email, "password": password, "full_name": "Child View"},
        headers=headers,
    )
    assert response.status_code == 201, response.text

    cv = TestClient(app)
    _login(cv, email, password)
    return cv


@pytest.fixture
def world(client, db_session):
    _register(client, "parent-a@example.com")
    headers_a = _headers(client)
    child_a = _create_child(client, headers_a, "Child A")
    device_a = _create_device(db_session, child_a, "Device A")

    client_b = TestClient(app)
    _register(client_b, "parent-b@example.com")
    headers_b = _headers(client_b)
    child_b = _create_child(client_b, headers_b, "Child B")
    device_b = _create_device(db_session, child_b, "Device B")

    admin_a, admin_child_a, admin_device_a = _seed_account(
        db_session, "admin-a", "admin-a@example.com", "Admin A", "admin",
        "Admin Child A", "Admin Device A",
    )
    admin_b, admin_child_b, admin_device_b = _seed_account(
        db_session, "admin-b", "admin-b@example.com", "Admin B", "admin",
        "Admin Child B", "Admin Device B",
    )

    return {
        "parent_client": client,
        "parent_headers": headers_a,
        "child_a": child_a,
        "child_b": child_b,
        "device_a": device_a,
        "device_b": device_b,
        "admin_a": admin_a,
        "admin_child_a": admin_child_a,
        "admin_device_a": admin_device_a,
        "admin_b": admin_b,
        "admin_child_b": admin_child_b,
        "admin_device_b": admin_device_b,
    }


class TestRegistrationAndRoleTampering:
    def test_public_registration_rejects_admin_role(self, client, db_session):
        response = client.post(
            "/auth/register",
            json={
                "full_name": "Evil Admin",
                "email": "evil-admin@example.com",
                "password": PASSWORD,
                "confirm_password": PASSWORD,
                "consent_accepted": True,
                "role": "admin",
            },
            headers={"Origin": ALLOWED_ORIGIN},
        )
        assert response.status_code == 422
        assert db_session.query(Parent).filter(
            Parent.email == "evil-admin@example.com"
        ).first() is None

    def test_public_registration_creates_parent_role(self, client, db_session):
        response = client.post(
            "/auth/register",
            json={
                "full_name": "Normal Parent",
                "email": "normal-parent@example.com",
                "password": PASSWORD,
                "confirm_password": PASSWORD,
                "consent_accepted": True,
            },
            headers={"Origin": ALLOWED_ORIGIN},
        )
        assert response.status_code == 201, response.text
        assert response.json()["user"]["role"] == "parent"

        parent = db_session.query(Parent).filter(
            Parent.email == "normal-parent@example.com"
        ).one()
        assert parent.role == "parent"

    def test_login_rejects_role_extra_field(self, client, db_session):
        _register(client, "login-parent@example.com")

        login_client = TestClient(app)
        response = login_client.post(
            "/auth/login",
            json={
                "email": "login-parent@example.com",
                "password": PASSWORD,
                "role": "admin",
            },
            headers={"Origin": ALLOWED_ORIGIN},
        )
        assert response.status_code == 422

    def test_provisioning_rejects_admin_role_extra(self, client, db_session):
        _register(client, "prov-parent@example.com")
        headers = _headers(client)
        child_id = _create_child(client, headers, "Child")

        response = client.post(
            f"/children/{child_id}/child-view",
            json={
                "email": "evil-cv@example.com",
                "password": PASSWORD,
                "full_name": "Evil Child View",
                "role": "admin",
                "parent_id": "evil",
                "child_id": "other",
            },
            headers=headers,
        )
        assert response.status_code == 422
        assert db_session.query(Parent).filter(
            Parent.email == "evil-cv@example.com"
        ).first() is None
        assert db_session.query(Parent).filter(Parent.role == "admin").count() == 0

    def test_provisioning_with_existing_admin_email_rejected(self, world, db_session):
        response = world["parent_client"].post(
            f"/children/{world['child_a']}/child-view",
            json={
                "email": "admin-a@example.com",
                "password": PASSWORD,
                "full_name": "Account Takeover",
            },
            headers=world["parent_headers"],
        )
        assert response.status_code == 409

        admin_client = TestClient(app)
        _login(admin_client, "admin-a@example.com")
        assert admin_client.get(f"/children/{world['admin_child_a'].id}").status_code == 200

    def test_child_update_rejects_role_extra(self, client, db_session):
        _register(client, "update-parent@example.com")
        headers = _headers(client)
        child_id = _create_child(client, headers, "Child")

        response = client.patch(
            f"/children/{child_id}",
            json={"name": "Renamed", "role": "admin"},
            headers=headers,
        )
        assert response.status_code == 422

        parent = db_session.query(Parent).filter(
            Parent.email == "update-parent@example.com"
        ).one()
        assert parent.role == "parent"

    def test_device_update_rejects_role_extra(self, client, db_session):
        _register(client, "device-update-parent@example.com")
        headers = _headers(client)
        child_id = _create_child(client, headers, "Child")
        device = _create_device(db_session, child_id, "Device")

        response = client.patch(
            f"/devices/{device.id}",
            json={"name": "Renamed", "role": "admin"},
            headers=headers,
        )
        assert response.status_code == 422

        parent = db_session.query(Parent).filter(
            Parent.email == "device-update-parent@example.com"
        ).one()
        assert parent.role == "parent"

    def test_invalid_role_rejected_by_database_constraint(self, db_session):
        parent = Parent(
            id="bad-role",
            email="bad-role@example.com",
            password_hash="hash",
            full_name="Bad Role",
            role="superadmin",
        )
        db_session.add(parent)
        with pytest.raises(IntegrityError):
            db_session.commit()
        db_session.rollback()


class TestAdminOwnerScoped:
    def test_admin_accesses_own_data_and_denies_others(self, world, db_session):
        admin_client = TestClient(app)
        _login(admin_client, "admin-a@example.com")

        assert admin_client.get(f"/children/{world['admin_child_a'].id}").status_code == 200
        assert admin_client.get(f"/devices/{world['admin_device_a'].id}").status_code == 200
        assert admin_client.get(
            "/reports/usage/daily", params={"child_id": world["admin_child_a"].id}
        ).status_code == 200
        assert admin_client.get(
            "/audit-logs", params={"child_id": world["admin_child_a"].id}
        ).status_code == 200
        assert admin_client.get("/access-requests", params={"child_id": world["admin_child_a"].id}).status_code == 200

        assert {child["id"] for child in admin_client.get("/children").json()["children"]} == {
            world["admin_child_a"].id
        }
        assert {device["id"] for device in admin_client.get("/devices").json()["devices"]} == {
            world["admin_device_a"].id
        }

        for child_id in (
            world["child_a"],
            world["child_b"],
            world["admin_child_b"],
        ):
            assert admin_client.get(f"/children/{child_id}").status_code == 404
            assert admin_client.get(
                "/reports/usage/daily", params={"child_id": child_id}
            ).status_code == 404

            audit_response = admin_client.get(
                "/audit-logs", params={"child_id": child_id}
            )
            assert audit_response.status_code == 200
            assert audit_response.json()["logs"] == []

            history_response = admin_client.get(
                "/reports/audit-history", params={"child_id": child_id}
            )
            assert history_response.status_code == 200
            assert history_response.json()["logs"] == []

            assert admin_client.get(
                "/access-requests", params={"child_id": child_id}
            ).status_code == 404

        assert admin_client.get(f"/devices/{world['device_a'].id}").status_code == 404
        assert admin_client.get(f"/devices/{world['device_b'].id}").status_code == 404
        assert admin_client.get(f"/devices/{world['admin_device_b'].id}").status_code == 404

    def test_admin_provisioning_forces_child_view_not_admin(self, world, db_session):
        admin_client = TestClient(app)
        _login(admin_client, "admin-a@example.com")
        headers = _headers(admin_client)

        response = admin_client.post(
            f"/children/{world['admin_child_a'].id}/child-view",
            json={
                "email": "admin-cv@example.com",
                "password": PASSWORD,
                "full_name": "Admin Child View",
            },
            headers=headers,
        )
        assert response.status_code == 201, response.text
        assert response.json()["role"] == "child-view"

        created = db_session.query(Parent).filter(
            Parent.email == "admin-cv@example.com"
        ).one()
        assert created.role == "child-view"
        assert created.child_view_child_id == world["admin_child_a"].id

    def test_admin_provisioning_rejects_admin_role_extra(self, world, db_session):
        admin_client = TestClient(app)
        _login(admin_client, "admin-a@example.com")
        headers = _headers(admin_client)

        response = admin_client.post(
            f"/children/{world['admin_child_a'].id}/child-view",
            json={
                "email": "admin-cv-2@example.com",
                "password": PASSWORD,
                "full_name": "Admin Child View 2",
                "role": "admin",
            },
            headers=headers,
        )
        assert response.status_code == 422
        assert db_session.query(Parent).filter(
            Parent.email == "admin-cv-2@example.com"
        ).first() is None


class TestNonAdminOwnership:
    def test_parent_cannot_access_admin_child(self, world):
        parent = world["parent_client"]

        assert parent.get(f"/children/{world['admin_child_a'].id}").status_code == 404
        assert parent.get(f"/devices/{world['admin_device_a'].id}").status_code == 404
        assert parent.get(
            "/reports/usage/daily", params={"child_id": world["admin_child_a"].id}
        ).status_code == 404
        assert parent.get(
            "/audit-logs", params={"child_id": world["admin_child_a"].id}
        ).status_code == 200
        assert parent.get(
            "/audit-logs", params={"child_id": world["admin_child_a"].id}
        ).json()["logs"] == []
        assert parent.get(
            "/access-requests", params={"child_id": world["admin_child_a"].id}
        ).status_code == 404

        response = parent.post(
            f"/children/{world['admin_child_a'].id}/child-view",
            json={
                "email": "parent-cv@example.com",
                "password": PASSWORD,
                "full_name": "Parent Child View",
            },
            headers=world["parent_headers"],
        )
        assert response.status_code == 404

    def test_child_view_cannot_access_admin_child(self, world, client, db_session):
        cv = _provision_and_login(
            client,
            world["parent_headers"],
            world["child_a"],
            "cv-admin-test@example.com",
        )

        assert cv.get(f"/children/{world['admin_child_a'].id}").status_code == 404
        assert cv.get(f"/devices/{world['admin_device_a'].id}").status_code == 404
        assert cv.get(
            "/reports/usage/daily", params={"child_id": world["admin_child_a"].id}
        ).status_code == 404
        assert cv.get(
            "/audit-logs", params={"child_id": world["admin_child_a"].id}
        ).status_code == 404
        assert cv.get(
            "/access-requests", params={"child_id": world["admin_child_a"].id}
        ).status_code == 404