"""Tests for child-view provisioning endpoint."""

import pytest
from fastapi.testclient import TestClient

from backend.app.core.config import CSRF_COOKIE_NAME
from backend.app.models import Parent, Child
from backend.app.services.auth import hash_password

ALLOWED_ORIGIN = "http://localhost:5173"


def _csrf(client):
    return client.cookies.get(CSRF_COOKIE_NAME, "")


def _headers(client):
    h = {"Origin": ALLOWED_ORIGIN}
    c = _csrf(client)
    if c:
        h["X-CSRF-Token"] = c
    return h


def _register(client, email, password="Password1234", full_name="Parent"):
    return client.post("/auth/register", json={
        "full_name": full_name, "email": email, "password": password,
        "confirm_password": password, "consent_accepted": True,
    }, headers={"Origin": ALLOWED_ORIGIN})


def _create_child(client, headers):
    r = client.post("/children", json={"name": "Kid", "age": 8}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_provision_own_child_success(client, db_session):
    _register(client, "p@example.com")
    headers = _headers(client)
    cid = _create_child(client, headers)
    r = client.post(f"/children/{cid}/child-view", json={
        "email": "cv@example.com", "password": "Password1234", "full_name": "Child View",
    }, headers=headers)
    assert r.status_code == 201, r.text
    data = r.json()
    assert data["role"] == "child-view"
    assert data["child_id"] == cid
    assert "password" not in data
    assert "password_hash" not in data
    # verify db
    cv = db_session.query(Parent).filter(Parent.email == "cv@example.com").first()
    assert cv is not None
    assert cv.role == "child-view"
    assert cv.child_view_child_id == cid
    assert cv.password_hash != "Password1234"


def test_provision_unauthenticated_rejected(client):
    r = client.post("/children/x/child-view", json={
        "email": "cv@example.com", "password": "Password1234", "full_name": "CV",
    }, headers={"Origin": ALLOWED_ORIGIN})
    assert r.status_code in (401, 403)


def test_provision_other_parent_child_rejected(client, db_session):
    _register(client, "p1@example.com")
    headers = _headers(client)
    # attempt to provision a child id not owned by this parent
    r = client.post("/children/nonexistent-child-id/child-view", json={
        "email": "cv2@example.com", "password": "Password1234", "full_name": "CV2",
    }, headers=headers)
    assert r.status_code in (403, 404)


def test_client_cannot_escalate_role_or_scope(client, db_session):
    _register(client, "p3@example.com")
    headers = _headers(client)
    cid = _create_child(client, headers)
    r = client.post(f"/children/{cid}/child-view", json={
        "email": "cv3@example.com", "password": "Password1234", "full_name": "CV3",
        "role": "admin", "parent_id": "evil", "child_id": "other",
    }, headers=headers)
    # extra fields forbidden
    assert r.status_code == 422


def test_duplicate_provisioning_rejected(client, db_session):
    _register(client, "p4@example.com")
    headers = _headers(client)
    cid = _create_child(client, headers)
    client.post(f"/children/{cid}/child-view", json={
        "email": "cv4@example.com", "password": "Password1234", "full_name": "CV4",
    }, headers=headers)
    r2 = client.post(f"/children/{cid}/child-view", json={
        "email": "cv5@example.com", "password": "Password1234", "full_name": "CV5",
    }, headers=headers)
    assert r2.status_code == 409


def test_invalid_input_rejected(client, db_session):
    _register(client, "p5@example.com")
    headers = _headers(client)
    cid = _create_child(client, headers)
    r = client.post(f"/children/{cid}/child-view", json={
        "email": "cv6@example.com", "password": "short", "full_name": "CV6",
    }, headers=headers)
    assert r.status_code == 422