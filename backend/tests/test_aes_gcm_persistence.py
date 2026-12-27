"""Tests for AES-GCM at-rest field encryption integration (Task A).

Verifies:
- Child create/update stores encrypted name/age, NOT plaintext.
- Audit log create stores encrypted old_value/new_value, NOT plaintext.
- Read paths decrypt correctly (children API, reports, audit history).
- Legacy plaintext rows (encrypted NULL) are readable via fallback.
- Events.subject remains plaintext (documented: required for SQL GROUP BY and
  idempotency duplicate detection; encrypting it would break reports).
"""

import base64
import os

import pytest
from sqlalchemy import select

from backend.app.core.crypto import encrypt_sensitive, decrypt_sensitive
from backend.app.models import Child, AuditLog


ALLOWED_ORIGIN = "http://localhost:5173"


def _register_and_login(client, email: str, password: str = "TestPass123") -> dict:
    client.post(
        "/auth/register",
        json={
            "full_name": "Test Parent",
            "email": email,
            "password": password,
            "confirm_password": password,
            "consent_accepted": True,
        },
        headers={"Origin": ALLOWED_ORIGIN},
    )
    csrf = client.cookies.get("ogk_csrf", "")
    return {"Origin": ALLOWED_ORIGIN, "X-CSRF-Token": csrf}


class TestChildEncryptionAtRest:
    """Child name/age are encrypted at rest; API returns decrypted values."""

    def test_create_child_stores_encrypted_not_plaintext(self, client, db_session):
        headers = _register_and_login(client, "enc-create@example.com")
        resp = client.post("/children", json={"name": "Alice", "age": 10}, headers=headers)
        assert resp.status_code == 201
        data = resp.json()
        assert data["name"] == "Alice"
        assert data["age"] == 10

        child = db_session.get(Child, data["id"])
        assert child is not None
        # Encrypted columns populated, plaintext NOT stored
        assert child.name_encrypted is not None
        assert decrypt_sensitive(child.name_encrypted) == "Alice"
        assert child.age_encrypted is not None
        assert int(decrypt_sensitive(child.age_encrypted)) == 10
        assert child.name is None
        assert child.age is None

    def test_update_child_encrypted(self, client, db_session):
        headers = _register_and_login(client, "enc-update@example.com")
        create = client.post("/children", json={"name": "Bob", "age": 8}, headers=headers)
        child_id = create.json()["id"]

        resp = client.patch(f"/children/{child_id}", json={"name": "Robert"}, headers=headers)
        assert resp.status_code == 200
        data = resp.json()
        assert data["name"] == "Robert"
        assert data["age"] == 8  # unchanged

        child = db_session.get(Child, child_id)
        assert decrypt_sensitive(child.name_encrypted) == "Robert"
        assert child.name is None
        assert int(decrypt_sensitive(child.age_encrypted)) == 8

    def test_update_age_encrypted(self, client, db_session):
        headers = _register_and_login(client, "enc-update-age@example.com")
        create = client.post("/children", json={"name": "Carol", "age": 9}, headers=headers)
        child_id = create.json()["id"]

        resp = client.patch(f"/children/{child_id}", json={"age": 14}, headers=headers)
        assert resp.status_code == 200
        assert resp.json()["age"] == 14
        assert resp.json()["name"] == "Carol"  # unchanged

        child = db_session.get(Child, child_id)
        assert int(decrypt_sensitive(child.age_encrypted)) == 14
        assert child.age is None
        assert decrypt_sensitive(child.name_encrypted) == "Carol"


class TestAuditLogEncryptionAtRest:
    """Audit log old_value/new_value are encrypted at rest; history returns decrypted."""

    def test_audit_log_stores_encrypted(self, client, db_session):
        headers = _register_and_login(client, "enc-audit@example.com")
        # Create a child -> generates CHILD_CREATED audit log with new_value
        client.post("/children", json={"name": "Dave", "age": 7}, headers=headers)

        logs = db_session.execute(
            select(AuditLog).where(AuditLog.action == "child_created")
        ).scalars().all()
        assert len(logs) >= 1
        log = logs[0]
        # Encrypted columns populated, plaintext NOT stored
        assert log.new_value_encrypted is not None
        assert decrypt_sensitive(log.new_value_encrypted) is not None
        assert log.new_value is None
        # old_value is None for creation (no previous state)
        assert log.old_value_encrypted is None
        assert log.old_value is None

    def test_audit_history_returns_decrypted_values(self, client):
        headers = _register_and_login(client, "enc-audit-history@example.com")
        client.post("/children", json={"name": "Eve", "age": 12}, headers=headers)

        resp = client.get("/reports/audit-history", headers=headers)
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] >= 1
        # Find the child_created log and verify new_value is decrypted JSON
        child_logs = [l for l in data["logs"] if l["action"] == "child_created"]
        assert len(child_logs) >= 1
        new_val = child_logs[0]["new_value"]
        assert new_val is not None
        # new_value should be a dict with name/age (decrypted from JSON string)
        assert isinstance(new_val, dict)
        assert "name" in new_val or "value" in new_val


class TestLegacyPlaintextFallback:
    """Legacy rows with plaintext but NULL encrypted are readable via fallback."""

    def test_legacy_child_readable_via_plaintext_fallback(self, client, db_session):
        headers = _register_and_login(client, "enc-legacy@example.com")
        # Create a child, then simulate legacy by writing plaintext and clearing encrypted
        create = client.post("/children", json={"name": "Frank", "age": 6}, headers=headers)
        child_id = create.json()["id"]

        # Simulate legacy state: plaintext populated, encrypted NULL
        child = db_session.get(Child, child_id)
        child.name = "Frank"
        child.age = 6
        child.name_encrypted = None
        child.age_encrypted = None
        db_session.commit()

        # API should return the plaintext via fallback
        resp = client.get(f"/children/{child_id}", headers=headers)
        assert resp.status_code == 200
        assert resp.json()["name"] == "Frank"
        assert resp.json()["age"] == 6

    def test_legacy_audit_log_readable_via_plaintext_fallback(self, client, db_session):
        headers = _register_and_login(client, "enc-legacy-audit@example.com")
        # Create child -> audit log with encrypted values
        client.post("/children", json={"name": "Grace", "age": 11}, headers=headers)

        # Simulate legacy: set plaintext old_value/new_value and clear encrypted
        log = db_session.execute(
            select(AuditLog).where(AuditLog.action == "child_created")
        ).scalars().first()
        assert log is not None
        log.old_value = '{"id": "x", "name": "Grace", "age": 11}'
        log.new_value = '{"id": "x", "name": "Grace", "age": 11}'
        log.old_value_encrypted = None
        log.new_value_encrypted = None
        db_session.commit()

        resp = client.get("/reports/audit-history", headers=headers)
        assert resp.status_code == 200
        data = resp.json()
        child_logs = [l for l in data["logs"] if l["action"] == "child_created"]
        assert len(child_logs) >= 1
        # Should return decrypted/parsed values from plaintext fallback
        assert child_logs[0]["new_value"] is not None


class TestEventsSubjectEncryptedAtRest:
    """Event.subject is AES-256-GCM encrypted at rest with an HMAC blind index.

    Replaces the earlier "remains plaintext" behavior: new events store ciphertext
    in subject_encrypted + a blind index and leave the plaintext column NULL. The
    authorized API response returns the decrypted subject.
    """

    def test_event_subject_is_encrypted_not_plaintext(self, client, db_session):
        """Events store the subject encrypted; the plaintext column is NULL."""
        from backend.app.models import Child, Device, Policy, Event
        from backend.app.models.event import decrypted_subject
        from backend.app.services.auth import _hash_token

        headers = _register_and_login(client, "enc-event-subject@example.com")
        child = client.post("/children", json={"name": "Hannah", "age": 13}, headers=headers).json()

        policy = Policy(
            id="enc-test-policy",
            child_id=child["id"],
            name="Test Policy",
            version=1,
            is_active=True,
            weekday_limit_min=90,
            weekend_limit_min=150,
        )
        device = Device(
            id="enc-test-device",
            child_id=child["id"],
            name="Test Device",
            device_token_hash=_hash_token("enc-test-token"),
        )
        db_session.add_all([policy, device])
        db_session.commit()

        # Ingest an event via the device token (endpoint is POST /events)
        resp = client.post(
            "/events",
            json={
                "ts": "2026-12-26T00:00:00Z",
                "device_id": "enc-test-device",
                "child_id": child["id"],
                "type": "app_start",
                "subject": "chrome.exe",
                "duration_sec": 300,
                "policy_id": "enc-test-policy",
            },
            headers={"Authorization": "Bearer enc-test-token"},
        )
        assert resp.status_code in (201, 200)
        # Authorized response exposes the decrypted subject.
        assert resp.json()["subject"] == "chrome.exe"

        event = db_session.execute(
            select(Event).where(Event.subject_blind_index.isnot(None))
        ).scalar_one_or_none()
        assert event is not None
        # Plaintext is NOT stored; ciphertext + blind index are present.
        assert event.subject is None
        assert event.subject_encrypted is not None
        assert decrypted_subject(event) == "chrome.exe"
