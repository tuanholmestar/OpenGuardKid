"""F5 focused security integration verification.

Covers the highest-risk, verifiable F5 requirements that are not already covered
by dedicated tests in this tree:
  - child-view read scope is restricted to the assigned child (child_view_child_id)
  - child-view cannot write; parent cross-tenant IDOR is denied; unauth is 401
  - session cookie flags / 12h lifetime / logout revocation / CSRF split
  - device access-token expiry + revocation + no plaintext token storage
  - WebSocket token extraction prefers the Authorization header (not URL)

Live WebSocket handshake and live Windows VM checks are NOT claimed here (see report).
"""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.models import Parent, Child, Device
from backend.app.services.auth import hash_password, _hash_token

ALLOWED_ORIGIN = "http://localhost:5173"
SESSION_COOKIE = "ogk_session"


def _mk_parent(db_session, email, password, role="parent", child_view_child_id=None):
    p = Parent(
        id=f"p-{email}",
        email=email,
        password_hash=hash_password(password),
        full_name="Test Parent",
        role=role,
        child_view_child_id=child_view_child_id,
        is_active=True,
        consent_accepted_at=datetime.now(timezone.utc),
    )
    db_session.add(p)
    db_session.commit()
    db_session.refresh(p)
    return p


def _mk_child(db_session, parent_id, name):
    c = Child(id=f"c-{parent_id}-{name}", parent_id=parent_id, name=name, age=10)
    db_session.add(c)
    db_session.commit()
    db_session.refresh(c)
    return c


def _login(client, email, password):
    r = client.post(
        "/auth/login",
        json={"email": email, "password": password},
        headers={"Origin": ALLOWED_ORIGIN},
    )
    assert r.status_code == 200, r.text
    return client.cookies.get("ogk_csrf", "")


# --- child-view read scope (the concrete gap) --------------------------------

def test_child_view_separate_login_can_read_assigned_child_only(client, db_session):
    owner = _mk_parent(db_session, "cv-owner@example.com", "OwnerPass123!")
    child1 = _mk_child(db_session, owner.id, "Assigned")
    child2 = _mk_child(db_session, owner.id, "Sibling")

    # child-view is a delegated login bound to child1, not the owner account
    _mk_parent(
        db_session, "cv-delegated@example.com", "CvPass123!",
        role="child-view", child_view_child_id=child1.id,
    )

    with TestClient(app) as cvc:
        _login(cvc, "cv-delegated@example.com", "CvPass123!")
        # Assigned child must be readable
        assert cvc.get(f"/children/{child1.id}").status_code == 200
        # Sibling (and any non-assigned child) must be denied
        assert cvc.get(f"/children/{child2.id}").status_code in (403, 404)


def test_child_view_owner_cannot_read_sibling(client, db_session):
    # child-view owns two children but is scoped to only one via child_view_child_id
    cv = _mk_parent(db_session, "cv-owner2@example.com", "CvPass123!", role="child-view")
    child1 = _mk_child(db_session, cv.id, "Assigned")
    child2 = _mk_child(db_session, cv.id, "Sibling")
    cv.child_view_child_id = child1.id
    db_session.commit()

    with TestClient(app) as cvc:
        _login(cvc, "cv-owner2@example.com", "CvPass123!")
        assert cvc.get(f"/children/{child1.id}").status_code == 200
        assert cvc.get(f"/children/{child2.id}").status_code in (403, 404)


def test_child_view_cannot_write_or_read_other_tenant(client, db_session):
    parent_a = _mk_parent(db_session, "fA@example.com", "Pass12345")
    child_a = _mk_child(db_session, parent_a.id, "A")
    parent_b = _mk_parent(db_session, "fB@example.com", "Pass12345")
    child_b = _mk_child(db_session, parent_b.id, "B")

    _mk_parent(
        db_session, "cv-rw@example.com", "CvPass123!",
        role="child-view", child_view_child_id=child_a.id,
    )

    with TestClient(app) as cvc:
        csrf = _login(cvc, "cv-rw@example.com", "CvPass123!")
        # write denied even with valid CSRF
        r = cvc.post(
            "/children",
            json={"name": "Nope", "age": 5},
            headers={"Origin": ALLOWED_ORIGIN, "X-CSRF-Token": csrf},
        )
        assert r.status_code == 403
        # other tenant's child denied
        assert cvc.get(f"/children/{child_b.id}").status_code in (403, 404)

    # unauthenticated read denied
    with TestClient(app) as anon:
        assert anon.get(f"/children/{child_a.id}").status_code == 401


# --- session / CSRF / cookie attributes --------------------------------------

def test_session_cookie_flags_and_12h_lifetime(client, db_session):
    _mk_parent(db_session, "sess@example.com", "Pass12345")
    r = client.post(
        "/auth/login",
        json={"email": "sess@example.com", "password": "Pass12345"},
        headers={"Origin": ALLOWED_ORIGIN},
    )
    assert r.status_code == 200
    header = r.headers.get("set-cookie", "")
    assert SESSION_COOKIE in header
    assert "HttpOnly" in header
    assert "SameSite=Lax" in header or "SameSite=lax" in header
    # 12 hours
    assert "Max-Age=43200" in header

    import backend.app.core.config as config
    # Secure is enforced in production (development over http cannot set Secure)
    assert config.SESSION_COOKIE_SECURE is config.IS_PRODUCTION
    if config.IS_PRODUCTION:
        assert config.SESSION_COOKIE_SECURE is True


def test_read_needs_no_csrf_but_write_does(client, db_session):
    p = _mk_parent(db_session, "csrf@example.com", "Pass12345")
    c = _mk_child(db_session, p.id, "C")
    _login(client, "csrf@example.com", "Pass12345")

    # read without CSRF token is fine
    assert client.get(f"/children/{c.id}").status_code == 200
    # mutating request without CSRF is rejected
    r = client.post(
        "/children",
        json={"name": "X", "age": 5},
        headers={"Origin": ALLOWED_ORIGIN},
    )
    assert r.status_code == 403


def test_logout_invalidates_server_side_session(client, db_session):
    _mk_parent(db_session, "logout@example.com", "Pass12345")
    _login(client, "logout@example.com", "Pass12345")
    assert client.get("/auth/me").status_code == 200
    r = client.post(
        "/auth/logout",
        headers={"Origin": ALLOWED_ORIGIN, "X-CSRF-Token": client.cookies.get("ogk_csrf", "")},
    )
    assert r.status_code == 200
    assert client.get("/auth/me").status_code == 401


# --- device token lifecycle / no plaintext -----------------------------------

def test_device_expired_and_revoked_rejected_no_plaintext(client, db_session):
    p = _mk_parent(db_session, "dev@example.com", "Pass12345")
    c = _mk_child(db_session, p.id, "C")
    raw = "raw-device-token-0123456789abcdef"
    d = Device(id="dev-1", child_id=c.id, name="D", device_token_hash=_hash_token(raw))
    db_session.add(d)
    db_session.commit()

    # token is stored hashed, not plaintext
    db_session.refresh(d)
    assert d.device_token_hash != raw
    assert d.device_token_hash == _hash_token(raw)

    # expired access token rejected by agent route
    d.access_token_expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db_session.commit()
    r = client.post("/heartbeat", headers={"Authorization": f"Bearer {raw}"})
    assert r.status_code == 401

    # revoked device rejected
    d.access_token_expires_at = datetime.now(timezone.utc) + timedelta(minutes=15)
    d.is_active = False
    db_session.commit()
    r2 = client.post("/heartbeat", headers={"Authorization": f"Bearer {raw}"})
    assert r2.status_code == 401


# --- WebSocket: token extraction prefers header over URL (live handshake not claimed) --

def test_ws_agent_extracts_token_from_header_not_url():
    from backend.app.api.ws_agent import _extract_token

    # Bearer header preferred
    ws = SimpleNamespace(
        headers={"authorization": "Bearer header-token"},
        query_params={"token": "query-token"},
    )
    assert _extract_token(ws) == "header-token"

    # fallback to query param only when no header (legacy)
    ws2 = SimpleNamespace(headers={}, query_params={"token": "query-token"})
    assert _extract_token(ws2) == "query-token"

    # no token at all
    ws3 = SimpleNamespace(headers={}, query_params={})
    assert _extract_token(ws3) is None