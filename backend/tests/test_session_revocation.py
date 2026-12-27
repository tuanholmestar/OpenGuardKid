"""Server-side session revocation and inactive-account security tests."""

import pytest
from fastapi.testclient import TestClient

from backend.app.core.config import CSRF_COOKIE_NAME, SESSION_COOKIE_NAME
from backend.app.main import app
from backend.app.models import Parent, Session as SessionModel
from backend.app.services.auth import (
    deactivate_account,
    revoke_all_user_sessions,
)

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


def _create_child(client, headers, name):
    response = client.post("/children", json={"name": name, "age": 10}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _provision_child_view(parent_client, headers, child_id, email, password):
    response = parent_client.post(
        f"/children/{child_id}/child-view",
        json={
            "email": email,
            "password": password,
            "full_name": "Child View",
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def _login_child_view(client, email, password):
    response = client.post(
        "/auth/login",
        json={"email": email, "password": password},
        headers={"Origin": ALLOWED_ORIGIN},
    )
    assert response.status_code == 200, response.text
    return response.json()["user"]["id"]


def _fresh_client():
    return TestClient(app)


def _fresh_client_with_token(token):
    client = _fresh_client()
    client.cookies.set(SESSION_COOKIE_NAME, token)
    return client


@pytest.fixture
def world(client, db_session):
    _register(client, "parent-a@example.com")
    headers = _headers(client)
    child_a = _create_child(client, headers, "Child A")
    child_b = _create_child(client, headers, "Child B")

    cv_a = _provision_child_view(
        client, headers, child_a, "cv-a@example.com", CHILD_VIEW_PASSWORD
    )
    cv_b = _provision_child_view(
        client, headers, child_b, "cv-b@example.com", CHILD_VIEW_PASSWORD
    )

    return {
        "parent_client": client,
        "parent_headers": headers,
        "child_a": child_a,
        "child_b": child_b,
        "cv_a": cv_a,
        "cv_b": cv_b,
    }


def _login_cv(email, password=CHILD_VIEW_PASSWORD):
    cv = _fresh_client()
    user_id = _login_child_view(cv, email, password)
    return cv, user_id, cv.cookies.get(SESSION_COOKIE_NAME)


class TestActiveAndInactiveLogin:
    def test_active_child_view_login_succeeds_and_never_exposes_tokens(self, world):
        cv, user_id, token = _login_cv("cv-a@example.com")

        assert user_id == world["cv_a"]["id"]
        assert token is not None

        response = cv.get("/children")
        assert response.status_code == 200
        assert {child["id"] for child in response.json()["children"]} == {world["child_a"]}

        body = cv.get("/auth/me").json()
        assert "session_token" not in body
        assert "csrf_token" not in body
        assert "password" not in str(body).lower()

    def test_inactive_child_view_login_rejected(self, world, db_session):
        deactivate_account(db_session, world["cv_a"]["id"])

        stale = _fresh_client()
        response = stale.post(
            "/auth/login",
            json={"email": "cv-a@example.com", "password": CHILD_VIEW_PASSWORD},
            headers={"Origin": ALLOWED_ORIGIN},
        )
        assert response.status_code == 401

    def test_inactive_child_view_direct_flag_rejects_login(self, world, db_session):
        parent = db_session.get(Parent, world["cv_a"]["id"])
        parent.is_active = False
        db_session.commit()

        stale = _fresh_client()
        response = stale.post(
            "/auth/login",
            json={"email": "cv-a@example.com", "password": CHILD_VIEW_PASSWORD},
            headers={"Origin": ALLOWED_ORIGIN},
        )
        assert response.status_code == 401


class TestChildViewSessionRevocation:
    def test_existing_child_view_session_works_before_revocation(self, world):
        cv, user_id, _ = _login_cv("cv-a@example.com")

        response = cv.get("/children")
        assert response.status_code == 200
        assert {child["id"] for child in response.json()["children"]} == {world["child_a"]}

    def test_deactivate_child_view_invalidates_existing_session(self, world, db_session):
        cv, user_id, token = _login_cv("cv-a@example.com")
        assert token is not None

        assert deactivate_account(db_session, user_id) is True

        response = cv.get("/children")
        assert response.status_code == 401

        stale = _fresh_client()
        stale.cookies.set(SESSION_COOKIE_NAME, token)
        assert stale.get("/children").status_code == 401

        assert (
            db_session.query(SessionModel)
            .filter(SessionModel.user_id == user_id)
            .count()
            == 0
        )

    def test_direct_inactive_flag_invalidates_existing_session(self, world, db_session):
        cv, user_id, token = _login_cv("cv-a@example.com")
        assert token is not None

        parent = db_session.get(Parent, user_id)
        parent.is_active = False
        db_session.commit()

        assert cv.get("/children").status_code == 401
        assert _fresh_client_with_token(token).get("/children").status_code == 401

    def test_revoke_all_user_sessions_invalidates_old_session(self, world, db_session):
        cv, user_id, token = _login_cv("cv-a@example.com")
        assert token is not None

        assert revoke_all_user_sessions(db_session, user_id) == 1

        stale = _fresh_client_with_token(token)
        assert stale.get("/children").status_code == 401

    def test_login_after_revocation_rejected(self, world, db_session):
        deactivate_account(db_session, world["cv_a"]["id"])

        stale = _fresh_client()
        response = stale.post(
            "/auth/login",
            json={"email": "cv-a@example.com", "password": CHILD_VIEW_PASSWORD},
            headers={"Origin": ALLOWED_ORIGIN},
        )
        assert response.status_code == 401


class TestParentAndMultiAccountIsolation:
    def test_parent_session_remains_valid_after_child_view_revocation(self, world, db_session):
        cv, user_id, _ = _login_cv("cv-a@example.com")
        assert cv.get("/children").status_code == 200

        deactivate_account(db_session, user_id)

        parent_response = world["parent_client"].get("/children")
        assert parent_response.status_code == 200
        assert {child["id"] for child in parent_response.json()["children"]} == {
            world["child_a"],
            world["child_b"],
        }

    def test_revoking_one_child_view_does_not_affect_other(self, world, db_session):
        cv_a, user_a, _ = _login_cv("cv-a@example.com")
        cv_b, user_b, _ = _login_cv("cv-b@example.com")

        assert cv_a.get("/children").status_code == 200
        assert cv_b.get("/children").status_code == 200

        deactivate_account(db_session, user_a)

        assert cv_a.get("/children").status_code == 401
        assert cv_b.get("/children").status_code == 200
        assert {child["id"] for child in cv_b.get("/children").json()["children"]} == {
            world["child_b"]
        }

    def test_deactivating_parent_does_not_change_other_parent_sessions(self, world, db_session):
        client_b = _fresh_client()
        _register(client_b, "parent-b@example.com")
        parent_b = db_session.query(Parent).filter(Parent.email == "parent-b@example.com").one()

        cv_a, user_a, _ = _login_cv("cv-a@example.com")

        deactivate_account(db_session, parent_b.id)

        assert world["parent_client"].get("/children").status_code == 200
        assert cv_a.get("/children").status_code == 200


class TestLogoutServerSideInvalidation:
    def test_child_view_logout_deletes_server_side_session(self, world):
        cv, user_id, token = _login_cv("cv-a@example.com")
        assert token is not None

        response = cv.post("/auth/logout", headers=_headers(cv))
        assert response.status_code == 200, response.text

        stale = _fresh_client_with_token(token)
        assert stale.get("/children").status_code == 401

    def test_parent_logout_deletes_server_side_session(self, world):
        parent = world["parent_client"]
        token = parent.cookies.get(SESSION_COOKIE_NAME)
        assert token is not None

        response = parent.post("/auth/logout", headers=_headers(parent))
        assert response.status_code == 200, response.text

        stale = _fresh_client_with_token(token)
        assert stale.get("/children").status_code == 401