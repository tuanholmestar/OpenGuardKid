"""Phase 5 reproduction harness for ISSUE-01 (pairing verify HTTP 422).

Purpose
-------
Reproduce the previously reported ``POST /pairing/verify -> 422
"Invalid pairing code"`` and determine whether it is a backend defect or a
test-data/config mismatch (e.g. verifying a valid code against the wrong
``child_id``).

Evidence (this file)
-------------------
- With the CORRECT ``child_id`` the full flow returns 200 and issues a device
  token that authenticates a subsequent request (``/heartbeat``).
- With a DIFFERENT ``child_id`` the same valid code returns 422, which is the
  expected contract behavior (422 = invalid code) and NOT a backend bug.

This matches the exhaustive matrix already covered by ``test_pairing.py`` and
``test_heartbeat.py`` (all passing). This file consolidates the reproduction
for ISSUE-01 and adds the explicit "token authenticates a subsequent request"
assertion.

Notes
-----
- ``/pairing/verify`` takes only ``(child_id, code)`` and has no ``device_id``
  parameter, so a "device mismatch" is not applicable to this endpoint. The
  client-supplied ``device_id`` binding is enforced on
  ``POST /access-requests`` (covered in ``test_reports_access_requests.py``).
- Security properties are preserved: HMAC-SHA256 + pepper, TTL, max attempts,
  single-use, constant-time compare. No production code is changed by this
  test-only module.
"""

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from backend.app.core.config import PAIRING_CODE_MAX_ATTEMPTS
from backend.app.models import PairingCode

ALLOWED_ORIGIN = "http://localhost:5173"


def _csrf(client: TestClient) -> str:
    return client.cookies.get("ogk_csrf", "")


def _auth_headers(client: TestClient) -> dict:
    headers = {"Origin": ALLOWED_ORIGIN}
    csrf = _csrf(client)
    if csrf:
        headers["X-CSRF-Token"] = csrf
    return headers


def _setup_parent_child(client: TestClient, db_session, email: str):
    """Register + login a parent and create one child. Returns (headers, child_id)."""
    client.post(
        "/auth/register",
        json={
            "full_name": "Repro Parent",
            "email": email,
            "password": "TestPass123",
            "confirm_password": "TestPass123",
            "consent_accepted": True,
        },
        headers={"Origin": ALLOWED_ORIGIN},
    )
    headers = _auth_headers(client)
    child = client.post(
        "/children", json={"name": "Repro Child", "age": 10}, headers=headers
    )
    assert child.status_code == 201
    return headers, child.json()["id"]


def _generate(client: TestClient, headers: dict, child_id: str, device_name: str = "Repro Device") -> str:
    response = client.post(
        "/pairing/generate",
        json={"child_id": child_id, "device_name": device_name},
        headers=headers,
    )
    assert response.status_code == 200
    return response.json()["code"]


def _verify(client: TestClient, child_id: str, code: str) -> object:
    # /pairing/verify is unauthenticated (Agent). Origin header is harmless.
    return client.post(
        "/pairing/verify",
        json={"child_id": child_id, "code": code},
        headers={"Origin": ALLOWED_ORIGIN},
    )


def test_valid_pairing_issues_token_and_heartbeat_succeeds(client, db_session):
    """ISSUE-01 happy path: correct child_id -> 200 + token; token works on /heartbeat."""
    headers, child_id = _setup_parent_child(client, db_session, "repro_valid@example.com")
    code = _generate(client, headers, child_id)

    response = _verify(client, child_id, code)
    assert response.status_code == 200
    data = response.json()
    assert data["device"]["child_id"] == child_id
    assert data["device"]["id"]
    assert data["device_token"]

    # Step 9: the issued device token authenticates a subsequent request.
    heartbeat = client.post(
        "/heartbeat",
        json={"policy_version": 0, "agent_version": "1.0.0"},
        headers={"Authorization": f"Bearer {data['device_token']}", "Origin": ALLOWED_ORIGIN},
    )
    assert heartbeat.status_code == 200
    assert "policy_version" in heartbeat.json()


def test_verify_with_mismatched_child_id_returns_422(client, db_session):
    """The reported 422: same valid code but a DIFFERENT child_id -> 422 (expected, not a bug)."""
    headers, child_id = _setup_parent_child(client, db_session, "repro_wrongchild@example.com")
    code = _generate(client, headers, child_id)

    response = _verify(client, "some-other-child-id", code)
    assert response.status_code == 422
    assert "Invalid pairing code" in response.json()["detail"]


def test_verify_with_wrong_code_returns_422(client, db_session):
    headers, child_id = _setup_parent_child(client, db_session, "repro_wrongcode@example.com")
    _generate(client, headers, child_id)

    response = _verify(client, child_id, "AAAAAAAA")  # valid format, wrong code
    assert response.status_code == 422
    assert "Invalid pairing code" in response.json()["detail"]


def test_verify_expired_returns_410(client, db_session):
    headers, child_id = _setup_parent_child(client, db_session, "repro_expired@example.com")
    code = _generate(client, headers, child_id)

    pairing_code = db_session.query(PairingCode).filter_by(child_id=child_id).first()
    pairing_code.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db_session.commit()

    response = _verify(client, child_id, code)
    assert response.status_code == 410
    assert "expired" in response.json()["detail"].lower()


def test_verify_reused_code_returns_422(client, db_session):
    headers, child_id = _setup_parent_child(client, db_session, "repro_used@example.com")
    code = _generate(client, headers, child_id)

    assert _verify(client, child_id, code).status_code == 200
    # Single-use: second verification is rejected.
    assert _verify(client, child_id, code).status_code == 422


def test_verify_max_attempts_exhausts_returns_422(client, db_session):
    headers, child_id = _setup_parent_child(client, db_session, "repro_max@example.com")
    code = _generate(client, headers, child_id)

    wrong_codes = ["BBBBBBBB", "CCCCCCCC", "DDDDDDDD", "EEEEEEEE"]
    for wrong_code in wrong_codes[: PAIRING_CODE_MAX_ATTEMPTS - 1]:
        assert _verify(client, child_id, wrong_code).status_code == 422

    # Next wrong attempt exhausts the code; the correct code now fails too.
    assert _verify(client, child_id, "FFFFFFFF").status_code == 422
    assert _verify(client, child_id, code).status_code == 422


def test_verify_invalid_format_returns_422(client, db_session):
    headers, child_id = _setup_parent_child(client, db_session, "repro_format@example.com")

    response = _verify(client, child_id, "invalid")  # not 8-char alphanumeric
    assert response.status_code == 422
