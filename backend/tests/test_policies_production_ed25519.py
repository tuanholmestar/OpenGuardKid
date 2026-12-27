"""Production Ed25519 policy integrity endpoint tests."""

import base64
import copy

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519
from fastapi.testclient import TestClient

import backend.app.services.policy_integrity as integrity
from backend.app.models import Policy
from backend.app.services.policy_integrity import (
    PolicySigningError,
    get_policy_integrity_info,
    sign_policy,
)
from agent.core.crypto import (
    canonicalize_policy_for_verification,
    load_ed25519_public_key,
    verify_ed25519_signature,
)

ALLOWED_ORIGIN = "http://localhost:5173"


def _auth_headers(client):
    csrf = client.cookies.get("ogk_csrf", "")
    headers = {"Origin": ALLOWED_ORIGIN}
    if csrf:
        headers["X-CSRF-Token"] = csrf
    return headers


def _create_test_setup(client, db_session, email):
    client.post(
        "/auth/register",
        json={
            "full_name": "Test Parent",
            "email": email,
            "password": "TestPass123",
            "confirm_password": "TestPass123",
            "consent_accepted": True,
        },
        headers={"Origin": ALLOWED_ORIGIN},
    )
    headers = _auth_headers(client)
    child_resp = client.post("/children", json={"name": "Test Child", "age": 10}, headers=headers)
    child_id = child_resp.json()["id"]
    parent_id = child_resp.json()["parent_id"]
    return headers, child_id, parent_id


def _default_group_limits():
    return {
        "study_unlimited": True,
        "study_min": 0,
        "games_min": 60,
        "entertainment_min": 60,
    }


def _default_schedule_matrix():
    return [[1] * 48 for _ in range(7)]


def _create_valid_policy_dict(child_id, parent_id, **overrides):
    base = {
        "child_id": child_id,
        "name": "Test Policy",
        "version": 1,
        "is_active": False,
        "weekday_limit_min": 90,
        "weekend_limit_min": 150,
        "group_limits_json": _default_group_limits(),
        "schedule_matrix_json": _default_schedule_matrix(),
        "app_rules_json": [],
        "blocked_web_categories_json": [],
        "safe_search_enabled": True,
        "created_by_parent_id": parent_id,
    }
    base.update(overrides)
    return base


def _generate_keypair():
    private_key = ed25519.Ed25519PrivateKey.generate()
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    public_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return (
        base64.b64encode(private_pem).decode(),
        base64.b64encode(public_pem).decode(),
        public_pem,
    )


def _patch_production(monkeypatch, private_b64, public_b64, key_id="ed25519-prod-v1"):
    monkeypatch.setattr(integrity, "IS_PRODUCTION", True)
    monkeypatch.setattr(integrity, "POLICY_ED25519_PRIVATE_KEY_B64", private_b64)
    monkeypatch.setattr(integrity, "POLICY_ED25519_PUBLIC_KEY_B64", public_b64)
    monkeypatch.setattr(integrity, "POLICY_SIGNING_KEY_ID", key_id)
    monkeypatch.setattr(
        integrity,
        "POLICY_SIGNING_SECRET",
        "production-secret-that-is-not-used-for-signing-0123456789",
    )


@pytest.fixture
def prod_keys(monkeypatch):
    private_b64, public_b64, public_pem = _generate_keypair()
    _patch_production(monkeypatch, private_b64, public_b64)
    return public_pem.decode()


@pytest.fixture
def prod_no_private(monkeypatch):
    private_b64, public_b64, _ = _generate_keypair()
    _patch_production(monkeypatch, private_b64, public_b64)
    monkeypatch.setattr(integrity, "POLICY_ED25519_PRIVATE_KEY_B64", None)
    return public_b64


def _make_active_policy(db_session, child_id, parent_id, policy_id="prod-active-pol"):
    policy = Policy(
        **_create_valid_policy_dict(
            child_id,
            parent_id,
            id=policy_id,
            name="Production Active",
            version=1,
            is_active=True,
        )
    )
    db_session.add(policy)
    db_session.commit()
    db_session.refresh(policy)
    return policy


def test_production_active_returns_ed25519_signature(client, db_session, prod_keys):
    public_pem = prod_keys
    headers, child_id, parent_id = _create_test_setup(client, db_session, "prod-active@example.com")
    policy = _make_active_policy(db_session, child_id, parent_id, policy_id="prod-active-pol-1")
    response = client.get(f"/children/{child_id}/policies/active", headers=headers)
    assert response.status_code == 200
    data = response.json()

    assert data["signature_algorithm"] == "Ed25519"
    assert data["key_id"] == "ed25519-prod-v1"
    assert data["hmac_signature"] is None
    assert data["hmac_algorithm"] is None

    public_key = load_ed25519_public_key(public_pem)
    canonical = canonicalize_policy_for_verification(data["policy"])
    assert verify_ed25519_signature(public_key, data["signature"], canonical) is True

    tampered = copy.deepcopy(data)
    tampered["policy"]["weekday_limit_min"] += 1
    tampered_canonical = canonicalize_policy_for_verification(tampered["policy"])
    assert verify_ed25519_signature(public_key, data["signature"], tampered_canonical) is False


def test_production_integrity_returns_ed25519_signature(client, db_session, prod_keys):
    public_pem = prod_keys
    headers, child_id, parent_id = _create_test_setup(client, db_session, "prod-integrity@example.com")
    policy = _make_active_policy(db_session, child_id, parent_id, policy_id="prod-int-pol-1")

    response = client.get(
        f"/children/{child_id}/policies/{policy.id}/integrity",
        headers=headers,
    )
    assert response.status_code == 200
    data = response.json()

    assert data["signature_algorithm"] == "Ed25519"
    assert data["key_id"] == "ed25519-prod-v1"
    assert data["hmac_signature"] is None
    assert data["hmac_algorithm"] is None
    assert data["algorithm"] == "SHA-256"
    assert len(data["checksum"]) == 64

    policy_detail = client.get(
        f"/children/{child_id}/policies/{policy.id}",
        headers=headers,
    ).json()
    public_key = load_ed25519_public_key(public_pem)
    canonical = canonicalize_policy_for_verification(policy_detail)
    assert verify_ed25519_signature(public_key, data["signature"], canonical) is True

    tampered = copy.deepcopy(policy_detail)
    tampered["allowed_domains"] = ["evil.example"]
    tampered_canonical = canonicalize_policy_for_verification(tampered)
    assert verify_ed25519_signature(public_key, data["signature"], tampered_canonical) is False


def test_production_missing_keys_fail_closed_without_hmac(client, db_session, prod_no_private):

    headers, child_id, parent_id = _create_test_setup(client, db_session, "prod-nokeys@example.com")
    policy = _make_active_policy(db_session, child_id, parent_id, policy_id="prod-nokeys-pol-1")

    with pytest.raises(integrity.PolicySigningError):
        integrity.sign_policy(policy)
    with pytest.raises(integrity.PolicySigningError):
        integrity.get_policy_integrity_info(policy)
    with pytest.raises(integrity.PolicySigningError):
        integrity.sign_policy(policy, algorithm="hmac")

    non_raising = TestClient(client.app, raise_server_exceptions=False)
    non_raising.cookies.update(client.cookies)
    response = non_raising.get(f"/children/{child_id}/policies/active", headers=headers)
    assert response.status_code == 500
    assert "BEGIN PRIVATE KEY" not in response.text
    assert "Internal Server Error" in response.text


def test_development_integrity_keeps_hmac(client, db_session, monkeypatch):
    monkeypatch.setattr(integrity, "IS_PRODUCTION", False)
    monkeypatch.setattr(integrity, "POLICY_ED25519_PRIVATE_KEY_B64", None)
    monkeypatch.setattr(integrity, "POLICY_ED25519_PUBLIC_KEY_B64", None)

    headers, child_id, parent_id = _create_test_setup(client, db_session, "dev-hmac@example.com")
    policy = _make_active_policy(db_session, child_id, parent_id, policy_id="dev-hmac-pol-1")

    response = client.get(
        f"/children/{child_id}/policies/{policy.id}/integrity",
        headers=headers,
    )
    assert response.status_code == 200
    data = response.json()
    assert data["signature_algorithm"] == "HMAC-SHA256"
    assert data["hmac_algorithm"] == "HMAC-SHA256"
    assert data["key_id"] is None
    assert data["signature"] == data["hmac_signature"]

    from backend.app.services.policy_integrity import verify_policy_signature_hmac

    assert verify_policy_signature_hmac(policy, data["signature"]) is True

    active = client.get(f"/children/{child_id}/policies/active", headers=headers)
    assert active.status_code == 200
    active_data = active.json()
    assert active_data["signature_algorithm"] == "HMAC-SHA256"
    assert active_data["hmac_algorithm"] == "HMAC-SHA256"
    assert active_data["signature"] == active_data["hmac_signature"]


def test_production_cross_parent_active_returns_404(client, db_session, prod_keys):
    prod_keys  # ensure production keys are patched
    headers_a, child_a, parent_a = _create_test_setup(client, db_session, "prod-owner@example.com")
    _make_active_policy(db_session, child_a, parent_a, policy_id="prod-owner-pol-1")

    client_b = TestClient(client.app)
    headers_b, child_b, parent_b = _create_test_setup(client_b, db_session, "prod-other@example.com")
    _make_active_policy(db_session, child_b, parent_b, policy_id="prod-other-pol-1")

    response = client.get(f"/children/{child_b}/policies/active", headers=headers_a)
    assert response.status_code == 404
    assert "Child not found" in response.json()["detail"]


def test_production_agent_response_uses_ed25519(prod_keys):
    policy = Policy(
        **_create_valid_policy_dict(
            "child-1",
            "parent-1",
            id="agent-prod-pol",
            name="Agent Production",
            version=1,
            is_active=True,
        )
    )
    response = integrity.get_agent_policy_response(policy)
    assert response["signature_algorithm"] == "Ed25519"
    assert response["key_id"] == "ed25519-prod-v1"


def test_production_agent_response_requires_ed25519(prod_no_private):
    policy = Policy(
        **_create_valid_policy_dict(
            "child-1",
            "parent-1",
            id="agent-prod-pol-2",
            name="Agent Production",
            version=1,
            is_active=True,
        )
    )
    with pytest.raises(integrity.PolicySigningError):
        integrity.get_agent_policy_response(policy)