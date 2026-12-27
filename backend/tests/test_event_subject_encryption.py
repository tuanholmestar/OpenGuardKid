"""Focused tests for AES-GCM event-subject encryption (Task 4).

Covers the required security behaviors: wrong-key rejection, fail-closed when
the production key is missing, blind-index separation from the encryption key,
NULL blind-index rows not merging in reports, legacy fallback, interrupted
backfill, unauthorized retrieval, backfill CLI idempotency, and migration
round-trip. All work uses isolated test databases/tempfiles; never a real DB.
"""

import base64
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text

from backend.app.core.database import Base
from backend.app.models import Child, Device, Event, Policy
from backend.app.models.event import decrypted_subject
from backend.app.services.event_subject_crypto import (
    decrypt_subject,
    encrypt_subject,
    subject_blind_index,
)
from backend.app.services.auth import _hash_token

BACKEND_DIR = Path(__file__).resolve().parents[1]
ALLOWED_ORIGIN = "http://localhost:5173"
AES_KEY_B64 = base64.urlsafe_b64encode(b"0123456789abcdef0123456789abcdef").decode("ascii")
OTHER_AES_KEY_B64 = base64.urlsafe_b64encode(b"ffffffffffffffffffffffffffffffff").decode("ascii")
BLIND_KEY = "b" * 32


def _register_and_login(client, email):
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
    csrf = client.cookies.get("ogk_csrf", "")
    return {"Origin": ALLOWED_ORIGIN, "X-CSRF-Token": csrf}


def _make_child_device_policy(client, db_session, email, device_id="dev-1", token="tok-1"):
    headers = _register_and_login(client, email)
    child = client.post("/children", json={"name": "Kid", "age": 10}, headers=headers).json()
    policy = Policy(id=f"pol-{device_id}", child_id=child["id"], name="P", version=1, is_active=True,
                    weekday_limit_min=60, weekend_limit_min=120)
    device = Device(id=device_id, child_id=child["id"], name="D", device_token_hash=_hash_token(token))
    db_session.add_all([policy, device])
    db_session.commit()
    return headers, child, device, policy


def _ingest(client, device_id, child_id, policy_id, subject, ts=None, etype="app_start", token="tok-1"):
    return client.post(
        "/events",
        json={
            "ts": (ts or datetime.now(timezone.utc)).isoformat(),
            "device_id": device_id,
            "child_id": child_id,
            "type": etype,
            "subject": subject,
            "duration_sec": 10,
            "policy_id": policy_id,
        },
        headers={"Authorization": f"Bearer {token}"},
    )


def _insert_legacy_event(db_session, device_id, child_id, policy_id, subject, ts=None, etype="domain_query"):
    """Insert a legacy plaintext event directly via SQL (NULL encrypted columns).

    The caller is responsible for committing; the shared db_session already has a
    transaction open so we do not begin a new one.
    """
    ts = ts or datetime.now(timezone.utc)
    db_session.execute(
        text(
            "INSERT INTO events (ts, device_id, child_id, type, subject, duration_sec, policy_id) "
            "VALUES (:ts, :d, :c, :t, :s, 0, :p)"
        ),
        {"ts": ts, "d": device_id, "c": child_id, "t": etype, "s": subject, "p": policy_id},
    )


# --- core crypto behaviors (in addition to test_event_subject_crypto.py) ---

def test_wrong_key_rejected(monkeypatch):
    monkeypatch.setenv("OGK_AES_GCM_KEY", AES_KEY_B64)
    monkeypatch.setenv("OGK_EVENT_SUBJECT_BLIND_INDEX_KEY", BLIND_KEY)
    ct = encrypt_subject("Chrome")
    monkeypatch.setenv("OGK_AES_GCM_KEY", OTHER_AES_KEY_B64)
    with pytest.raises(Exception):
        decrypt_subject(ct)


def test_missing_production_key_fails_closed(monkeypatch):
    """No encryption key => no plaintext fallback; encryption raises."""
    monkeypatch.delenv("OGK_AES_GCM_KEY", raising=False)
    monkeypatch.setenv("OGK_EVENT_SUBJECT_BLIND_INDEX_KEY", BLIND_KEY)
    with pytest.raises(Exception):
        encrypt_subject("Chrome")


def test_blind_index_separate_from_encryption_key(monkeypatch):
    """Blind index depends on the blind key, not the AES key."""
    monkeypatch.setenv("OGK_AES_GCM_KEY", AES_KEY_B64)
    monkeypatch.setenv("OGK_EVENT_SUBJECT_BLIND_INDEX_KEY", BLIND_KEY)
    idx_a = subject_blind_index("Chrome")
    # Changing the AES key must not change the blind index (separate keys).
    monkeypatch.setenv("OGK_AES_GCM_KEY", OTHER_AES_KEY_B64)
    idx_b = subject_blind_index("Chrome")
    assert idx_a == idx_b
    # Changing the blind key must change it.
    monkeypatch.setenv("OGK_EVENT_SUBJECT_BLIND_INDEX_KEY", "c" * 32)
    assert subject_blind_index("Chrome") != idx_a
    # Blind index is not the ciphertext.
    monkeypatch.setenv("OGK_AES_GCM_KEY", AES_KEY_B64)
    monkeypatch.setenv("OGK_EVENT_SUBJECT_BLIND_INDEX_KEY", BLIND_KEY)
    assert subject_blind_index("Chrome") != encrypt_subject("Chrome")


# --- integration: persistence, retrieval, reports, authorization ---

def test_new_event_persists_no_plaintext_and_decrypts(client, db_session):
    headers, child, device, policy = _make_child_device_policy(client, db_session, "enc-int@example.com")
    resp = _ingest(client, device.id, child["id"], policy.id, "example.com")
    assert resp.status_code in (201, 200)
    assert resp.json()["subject"] == "example.com"  # authorized response decrypts

    ev = db_session.query(Event).filter(Event.device_id == device.id).one()
    assert ev.subject is None                     # plaintext not stored
    assert ev.subject_encrypted is not None
    assert ev.subject_blind_index == subject_blind_index("example.com")
    assert decrypted_subject(ev) == "example.com"


def test_retrieval_requires_ownership(client, db_session):
    from fastapi.testclient import TestClient
    from backend.app.main import app
    from backend.app.core.database import get_db

    _headers_a, child_a, device_a, policy_a = _make_child_device_policy(
        client, db_session, "owner@example.com", device_id="dev-a", token="tok-a"
    )
    # Separate client/session for parent B so cookies don't bleed across parents.
    client_b = TestClient(app)
    with client_b:
        r = client_b.post(
            "/auth/register",
            json={
                "full_name": "Other Parent",
                "email": "other@example.com",
                "password": "TestPass123",
                "confirm_password": "TestPass123",
                "consent_accepted": True,
            },
            headers={"Origin": ALLOWED_ORIGIN},
        )
        assert r.status_code in (201, 200), r.text
        csrf_b = client_b.cookies.get("ogk_csrf", "")
    headers_b = {"Origin": ALLOWED_ORIGIN, "X-CSRF-Token": csrf_b}

    resp = _ingest(client, device_a.id, child_a["id"], policy_a.id, "secret.example", token="tok-a")
    assert resp.status_code in (201, 200)
    event_id = resp.json()["id"]

    # Parent B (different child) cannot retrieve parent A's event subject.
    denied = client_b.get(f"/events/{event_id}?child_id={child_a['id']}", headers=headers_b)
    assert denied.status_code == 404
    # And cannot list A's child events.
    listed = client_b.get(f"/events?child_id={child_a['id']}", headers=headers_b)
    assert listed.status_code == 404
    app.dependency_overrides.clear()


def test_reports_group_identical_subjects_and_keep_null_index_separate(client, db_session):
    headers, child, device, policy = _make_child_device_policy(client, db_session, "report@example.com")
    # Two encrypted events with the same subject -> one aggregated group.
    _ingest(client, device.id, child["id"], policy.id, "dup.example", etype="domain_query")
    _ingest(client, device.id, child["id"], policy.id, "dup.example", etype="domain_query")
    # Three legacy rows with NULL blind index and distinct subjects -> each separate.
    _insert_legacy_event(db_session, device.id, child["id"], policy.id, "legacy-one.example")
    _insert_legacy_event(db_session, device.id, child["id"], policy.id, "legacy-two.example")
    _insert_legacy_event(db_session, device.id, child["id"], policy.id, "legacy-three.example")
    db_session.commit()

    resp = client.get(f"/reports/top-domains?child_id={child['id']}", headers=headers)
    assert resp.status_code == 200
    domains = {d["domain"]: d["count"] for d in resp.json()["top_domains"]}
    # Identical encrypted subjects aggregate into one group.
    assert domains.get("dup.example") == 2
    # NULL-blind-index legacy subjects stay separate (never merged into one bucket).
    assert domains.get("legacy-one.example") == 1
    assert domains.get("legacy-two.example") == 1
    assert domains.get("legacy-three.example") == 1
    # There is no single group swallowing all three legacy subjects.
    assert sum(1 for d in domains if d.startswith("legacy-")) == 3


def test_legacy_row_retrieval_falls_back_to_plaintext(client, db_session):
    headers, child, device, policy = _make_child_device_policy(client, db_session, "legacy@example.com")
    _insert_legacy_event(db_session, device.id, child["id"], policy.id, "oldsite.example")
    db_session.commit()
    ev = db_session.query(Event).filter(Event.subject == "oldsite.example").one()
    # Legacy row has NULL encrypted columns but a plaintext subject; decrypt helper falls back.
    assert ev.subject_encrypted is None and ev.subject_blind_index is None
    assert decrypted_subject(ev) == "oldsite.example"


def test_idempotency_still_works(client, db_session):
    headers, child, device, policy = _make_child_device_policy(client, db_session, "idem@example.com")
    payload = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "device_id": device.id,
        "child_id": child["id"],
        "type": "app_start",
        "subject": "idem.example",
        "duration_sec": 5,
        "policy_id": policy.id,
    }
    r1 = client.post("/events", json=payload, headers={"Authorization": "Bearer tok-1"})
    r2 = client.post("/events", json=payload, headers={"Authorization": "Bearer tok-1"})
    assert r1.status_code in (201, 200)
    assert r2.status_code == 200  # duplicate returns existing, not 201
    assert r1.json()["id"] == r2.json()["id"]


# --- backfill script (dry-run default, --apply, idempotent, interrupted rows) ---

def _run_backfill(db_url, *args):
    env = os.environ.copy()
    env["OGK_AES_GCM_KEY"] = AES_KEY_B64
    env["OGK_EVENT_SUBJECT_BLIND_INDEX_KEY"] = BLIND_KEY
    return subprocess.run(
        [sys.executable, str(BACKEND_DIR / "scripts" / "backfill_event_subjects.py"),
         "--database-url", db_url, *args],
        capture_output=True, text=True, env=env,
    )


def _make_legacy_db(path):
    eng = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(eng)
    from sqlalchemy.orm import Session
    with Session(eng) as s:
        # Minimal device/child/policy-free rows: backfill doesn't need FKs, but events
        # table has FKs; SQLite foreign_keys are off by default, so raw inserts are fine.
        for subj in ("legacy-a.example", "legacy-b.example", "legacy-c.example"):
            s.execute(text(
                "INSERT INTO events (ts, device_id, child_id, type, subject, duration_sec, policy_id) "
                "VALUES (:ts, 'd', 'c', 'app_start', :s, 0, 'p')"
            ), {"ts": datetime.now(timezone.utc), "s": subj})
        # An interrupted row: ciphertext present but blind index missing.
        from backend.app.services.event_subject_crypto import encrypt_subject
        s.execute(text(
            "INSERT INTO events (ts, device_id, child_id, type, subject, duration_sec, policy_id, subject_encrypted) "
            "VALUES (:ts, 'd', 'c', 'app_start', 'interrupted.example', 0, 'p', :ct)"
        ), {"ts": datetime.now(timezone.utc), "ct": encrypt_subject("interrupted.example")})
        s.commit()
    eng.dispose()
    return str(path)


def test_backfill_dry_run_then_apply_idempotent(tmp_path):
    db_path = tmp_path / "legacy.db"
    db_url = f"sqlite:///{db_path}"
    _make_legacy_db(db_path)

    # Dry-run: no changes.
    dry = _run_backfill(db_url)
    assert dry.returncode == 0, dry.stderr
    assert "DRY-RUN" in dry.stdout
    eng = create_engine(db_url)
    from sqlalchemy.orm import Session
    with Session(eng) as s:
        rows = {r.subject: r for r in s.execute(text("SELECT subject, subject_encrypted, subject_blind_index FROM events")).all()}
        # The two fully-plaintext legacy rows must remain unencrypted after dry-run
        # (the pre-seeded "interrupted" row legitimately has ciphertext by design).
        assert rows["legacy-a.example"].subject_encrypted is None
        assert rows["legacy-b.example"].subject_encrypted is None
    eng.dispose()

    # Apply: encrypts all eligible (3 legacy + 1 interrupted).
    app = _run_backfill(db_url, "--apply")
    assert app.returncode == 0, app.stderr
    assert "APPLIED" in app.stdout
    eng = create_engine(db_url)
    with Session(eng) as s:
        rows = s.execute(text("SELECT subject, subject_encrypted, subject_blind_index FROM events ORDER BY subject")).all()
        assert len(rows) == 4
        for r in rows:
            assert r.subject_encrypted is not None
            assert r.subject_blind_index == subject_blind_index(r.subject)
            assert decrypt_subject(r.subject_encrypted) == r.subject
        # Plaintext retained until removal (does not delete plaintext).
        assert all(r.subject is not None for r in rows)
    eng.dispose()

    # Re-run (idempotent): nothing new applied.
    again = _run_backfill(db_url, "--apply")
    assert again.returncode == 0, again.stderr
    assert "applied=0" in again.stdout


# --- migration round-trip for the new subject-nullability migration ---

def test_new_migration_roundtrip_isolated(tmp_path):
    from alembic import command
    from alembic.config import Config

    db_path = tmp_path / "mig.db"
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", "sqlite:///" + str(db_path))

    command.upgrade(cfg, "head")
    from sqlalchemy import inspect, create_engine
    eng = create_engine(f"sqlite:///{db_path}")
    cols = {c["name"]: c for c in inspect(eng).get_columns("events")}
    assert cols["subject"]["nullable"] is True
    assert "subject_encrypted" in cols and "subject_blind_index" in cols

    command.downgrade(cfg, "k1l2m3n4o5p6_add_event_subject_encryption_foundation")
    cols2 = {c["name"]: c for c in inspect(eng).get_columns("events")}
    assert cols2["subject"]["nullable"] is False
    # Re-upgrade works (coherent).
    command.upgrade(cfg, "head")
    assert inspect(eng).has_table("events")
    eng.dispose()