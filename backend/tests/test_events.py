"""Tests for Event Ingestion API endpoints."""

import pytest
from fastapi.testclient import TestClient
from datetime import datetime, timezone, timedelta

from backend.app.models import Parent, Child, Device, Event, Policy
from backend.app.services.auth import _hash_token

ALLOWED_ORIGIN = "http://localhost:5173"


def _device_auth_headers(device_token: str) -> dict:
    return {"Authorization": f"Bearer {device_token}"}


def _parent_headers(client: TestClient, db_session, child: Child) -> dict:
    """Register+login a parent, make them own `child`, return auth headers."""
    client.post("/auth/register", json={
        "full_name": "Events Parent",
        "email": "events-parent@example.com",
        "password": "EventPass123",
        "confirm_password": "EventPass123",
        "consent_accepted": True,
    }, headers={"Origin": ALLOWED_ORIGIN})
    parent = db_session.query(Parent).filter(Parent.email == "events-parent@example.com").first()
    child.parent_id = parent.id
    db_session.commit()
    csrf = client.cookies.get("ogk_csrf", "")
    return {"Origin": ALLOWED_ORIGIN, "X-CSRF-Token": csrf}


def _make_device(db_session, child, token="test-device-token", is_active=True):
    device = Device(
        id="evt-device-1",
        child_id=child.id,
        name="Event Device",
        device_token_hash=_hash_token(token),
        is_active=is_active,
    )
    db_session.add(device)
    db_session.commit()
    db_session.refresh(device)
    return device


def _make_policy(db_session, child, version=1, is_active=True):
    policy = Policy(
        id="evt-policy-1", child_id=child.id, name="Event Policy", version=version,
        is_active=is_active, weekday_limit_min=60, weekend_limit_min=120,
    )
    db_session.add(policy)
    db_session.commit()
    db_session.refresh(policy)
    return policy


class TestEventIngestion:
    """POST /events (single event)."""

    def test_pending_wipe_blocks_single_and_batch_event_ingestion(
        self, client, db_session, test_parent, test_child
    ):
        device = _make_device(db_session, test_child)
        policy = _make_policy(db_session, test_child)
        device.pending_data_wipe_at = datetime.now(timezone.utc)
        db_session.commit()
        ts = datetime.now(timezone.utc)
        event_payload = {
            "ts": ts.isoformat(),
            "device_id": device.id,
            "child_id": test_child.id,
            "type": "app_start",
            "subject": "Chrome",
            "duration_sec": 120,
            "policy_id": policy.id,
        }

        single = client.post(
            "/events",
            json=event_payload,
            headers=_device_auth_headers("test-device-token"),
        )
        batch = client.post(
            "/events/batch",
            json={"events": [event_payload]},
            headers=_device_auth_headers("test-device-token"),
        )

        assert single.status_code == 409
        assert batch.status_code == 409
        assert db_session.query(Event).filter(Event.device_id == device.id).count() == 0

    def test_ingest_event_success(self, client, db_session, test_parent, test_child):
        device = _make_device(db_session, test_child)
        policy = _make_policy(db_session, test_child)
        ts = datetime.now(timezone.utc)

        response = client.post("/events", json={
            "ts": ts.isoformat(),
            "device_id": device.id,
            "child_id": test_child.id,
            "type": "app_start",
            "subject": "Chrome",
            "duration_sec": 120,
            "policy_id": policy.id,
        }, headers=_device_auth_headers("test-device-token"))

        assert response.status_code == 201
        data = response.json()
        assert data["device_id"] == device.id
        assert data["child_id"] == test_child.id
        assert data["type"] == "app_start"
        assert data["subject"] == "Chrome"
        assert data["duration_sec"] == 120

        # Stored in database
        event = db_session.get(Event, data["id"])
        assert event is not None
        assert event.idempotency_key is None

    def test_ingest_event_idempotency_key(self, client, db_session, test_parent, test_child):
        device = _make_device(db_session, test_child)
        policy = _make_policy(db_session, test_child)
        ts = datetime.now(timezone.utc)
        headers = _device_auth_headers("test-device-token")

        # First request
        r1 = client.post("/events", json={
            "ts": ts.isoformat(), "device_id": device.id, "child_id": test_child.id,
            "type": "app_start", "subject": "Chrome", "duration_sec": 0, "policy_id": policy.id,
        }, headers={**headers, "Idempotency-Key": "key-1"})
        assert r1.status_code == 201
        first_id = r1.json()["id"]

        # Retry with same idempotency key -> returns existing, no duplicate
        r2 = client.post("/events", json={
            "ts": ts.isoformat(), "device_id": device.id, "child_id": test_child.id,
            "type": "app_start", "subject": "Chrome", "duration_sec": 0, "policy_id": policy.id,
        }, headers={**headers, "Idempotency-Key": "key-1"})
        assert r2.status_code == 200
        assert r2.json()["id"] == first_id

        count = db_session.query(Event).filter(Event.device_id == device.id).count()
        assert count == 1

    def test_ingest_event_idempotency_same_key_different_payload_409(
        self, client, db_session, test_parent, test_child
    ):
        device = _make_device(db_session, test_child)
        policy = _make_policy(db_session, test_child)
        ts = datetime.now(timezone.utc)
        headers = _device_auth_headers("test-device-token")

        client.post("/events", json={
            "ts": ts.isoformat(), "device_id": device.id, "child_id": test_child.id,
            "type": "app_start", "subject": "Chrome", "duration_sec": 0, "policy_id": policy.id,
        }, headers={**headers, "Idempotency-Key": "key-2"})
        # Same key, different duration -> conflict.
        response = client.post("/events", json={
            "ts": ts.isoformat(), "device_id": device.id, "child_id": test_child.id,
            "type": "app_start", "subject": "Chrome", "duration_sec": 999, "policy_id": policy.id,
        }, headers={**headers, "Idempotency-Key": "key-2"})
        assert response.status_code == 409
        # Only one event persisted for this device.
        assert db_session.query(Event).filter(Event.device_id == device.id).count() == 1

    def test_ingest_event_idempotency_key_scoped_to_device(
        self, client, db_session, test_parent, test_child
    ):
        # Device 1 with its own token.
        _make_device(db_session, test_child)
        # A second device for the same child, with its own token.
        other_device = Device(
            id="evt-device-2", child_id=test_child.id, name="Event Device 2",
            device_token_hash=_hash_token("test-device-token-2"), is_active=True,
        )
        db_session.add(other_device)
        policy = _make_policy(db_session, test_child)
        ts = datetime.now(timezone.utc)
        db_session.commit()

        # Device 1 ingests with key-3.
        r1 = client.post("/events", json={
            "ts": ts.isoformat(), "device_id": "evt-device-1", "child_id": test_child.id,
            "type": "app_start", "subject": "AppA", "duration_sec": 10, "policy_id": policy.id,
        }, headers={**_device_auth_headers("test-device-token"), "Idempotency-Key": "key-3"})
        assert r1.status_code == 201

        # Device 2 uses the SAME key-3 but different payload -> must NOT see
        # device 1's event; it creates its own event (201).
        r2 = client.post("/events", json={
            "ts": ts.isoformat(), "device_id": "evt-device-2", "child_id": test_child.id,
            "type": "app_start", "subject": "AppB", "duration_sec": 20, "policy_id": policy.id,
        }, headers={**_device_auth_headers("test-device-token-2"), "Idempotency-Key": "key-3"})
        assert r2.status_code == 201
        assert r2.json()["id"] != r1.json()["id"]
        assert r2.json()["device_id"] == "evt-device-2"

        # Each device has exactly one event; no cross-device leakage.
        assert db_session.query(Event).filter(Event.device_id == "evt-device-1").count() == 1
        assert db_session.query(Event).filter(Event.device_id == "evt-device-2").count() == 1

    def test_ingest_event_without_idempotency_key(
        self, client, db_session, test_parent, test_child
    ):
        device = _make_device(db_session, test_child)
        policy = _make_policy(db_session, test_child)
        ts = datetime.now(timezone.utc)
        headers = _device_auth_headers("test-device-token")

        # No idempotency key: each request creates its own event (content-hash
        # dedup only matches an identical prior row).
        r1 = client.post("/events", json={
            "ts": ts.isoformat(), "device_id": device.id, "child_id": test_child.id,
            "type": "app_start", "subject": "Chrome", "duration_sec": 0, "policy_id": policy.id,
        }, headers=headers)
        assert r1.status_code == 201

        # Response schema omits idempotency_key; verify via the database.
        event = db_session.get(Event, r1.json()["id"])
        assert event is not None
        assert event.idempotency_key is None

    def test_ingest_event_idempotency_unique_constraint(
        self, client, db_session, test_parent, test_child
    ):
        device = _make_device(db_session, test_child)
        policy = _make_policy(db_session, test_child)
        ts = datetime.now(timezone.utc)
        headers = _device_auth_headers("test-device-token")

        # Directly persist two rows with the same (device_id, idempotency_key)
        # to prove the database-level uniqueness constraint rejects duplicates.
        from sqlalchemy.exc import IntegrityError
        from sqlalchemy import select

        db_session.add(Event(
            ts=ts, device_id=device.id, child_id=test_child.id,
            type="app_start", subject="Dup", duration_sec=1, policy_id=policy.id,
            idempotency_key="dup-key",
        ))
        db_session.commit()
        duplicate = Event(
            ts=ts, device_id=device.id, child_id=test_child.id,
            type="app_start", subject="Dup2", duration_sec=2, policy_id=policy.id,
            idempotency_key="dup-key",
        )
        db_session.add(duplicate)
        try:
            db_session.commit()
            raised = False
        except IntegrityError:
            db_session.rollback()
            raised = True
        assert raised, "Expected IntegrityError for duplicate (device_id, idempotency_key)"

    def test_ingest_event_device_id_mismatch(self, client, db_session, test_parent, test_child):
        device = _make_device(db_session, test_child)
        policy = _make_policy(db_session, test_child)

        response = client.post("/events", json={
            "ts": datetime.now(timezone.utc).isoformat(),
            "device_id": "other-device", "child_id": test_child.id,
            "type": "app_start", "subject": "Chrome", "duration_sec": 0, "policy_id": policy.id,
        }, headers=_device_auth_headers("test-device-token"))

        assert response.status_code == 403

    def test_ingest_event_child_id_mismatch(self, client, db_session, test_parent, test_child):
        device = _make_device(db_session, test_child)
        policy = _make_policy(db_session, test_child)

        response = client.post("/events", json={
            "ts": datetime.now(timezone.utc).isoformat(),
            "device_id": device.id, "child_id": "other-child",
            "type": "app_start", "subject": "Chrome", "duration_sec": 0, "policy_id": policy.id,
        }, headers=_device_auth_headers("test-device-token"))

        assert response.status_code == 403

    def test_ingest_event_missing_auth(self, client, db_session, test_parent, test_child):
        device = _make_device(db_session, test_child)
        policy = _make_policy(db_session, test_child)

        response = client.post("/events", json={
            "ts": datetime.now(timezone.utc).isoformat(),
            "device_id": device.id, "child_id": test_child.id,
            "type": "app_start", "subject": "Chrome", "duration_sec": 0, "policy_id": policy.id,
        })
        assert response.status_code == 401

    def test_ingest_event_invalid_token(self, client, db_session, test_parent, test_child):
        device = _make_device(db_session, test_child)
        policy = _make_policy(db_session, test_child)

        response = client.post("/events", json={
            "ts": datetime.now(timezone.utc).isoformat(),
            "device_id": device.id, "child_id": test_child.id,
            "type": "app_start", "subject": "Chrome", "duration_sec": 0, "policy_id": policy.id,
        }, headers=_device_auth_headers("invalid-token"))
        assert response.status_code == 401

    def test_ingest_event_revoked_device(self, client, db_session, test_parent, test_child):
        device = _make_device(db_session, test_child, is_active=False)
        policy = _make_policy(db_session, test_child)

        response = client.post("/events", json={
            "ts": datetime.now(timezone.utc).isoformat(),
            "device_id": device.id, "child_id": test_child.id,
            "type": "app_start", "subject": "Chrome", "duration_sec": 0, "policy_id": policy.id,
        }, headers=_device_auth_headers("test-device-token"))
        assert response.status_code == 401

    def test_ingest_event_future_timestamp(self, client, db_session, test_parent, test_child):
        device = _make_device(db_session, test_child)
        policy = _make_policy(db_session, test_child)
        future = datetime.now(timezone.utc) + timedelta(hours=1)

        response = client.post("/events", json={
            "ts": future.isoformat(), "device_id": device.id, "child_id": test_child.id,
            "type": "app_start", "subject": "Chrome", "duration_sec": 0, "policy_id": policy.id,
        }, headers=_device_auth_headers("test-device-token"))
        assert response.status_code == 422

    def test_ingest_event_wrong_policy_child(self, client, db_session, test_parent, test_child):
        device = _make_device(db_session, test_child)
        # policy belongs to a different child
        other_child = Child(id="other-child", parent_id=test_parent.id, name="Other", age=5)
        db_session.add(other_child)
        db_session.commit()
        other_policy = Policy(id="other-policy", child_id=other_child.id, name="Other Policy",
                              version=1, is_active=True, weekday_limit_min=60, weekend_limit_min=120)
        db_session.add(other_policy)
        db_session.commit()

        response = client.post("/events", json={
            "ts": datetime.now(timezone.utc).isoformat(),
            "device_id": device.id, "child_id": test_child.id,
            "type": "app_start", "subject": "Chrome", "duration_sec": 0, "policy_id": other_policy.id,
        }, headers=_device_auth_headers("test-device-token"))
        assert response.status_code == 422

    def test_ingest_event_batch(self, client, db_session, test_parent, test_child):
        device = _make_device(db_session, test_child)
        policy = _make_policy(db_session, test_child)
        ts = datetime.now(timezone.utc)

        response = client.post("/events/batch", json={
            "events": [
                {"ts": ts.isoformat(), "device_id": device.id, "child_id": test_child.id,
                 "type": "app_start", "subject": "Chrome", "duration_sec": 10, "policy_id": policy.id},
                {"ts": ts.isoformat(), "device_id": device.id, "child_id": test_child.id,
                 "type": "domain_query", "subject": "example.com", "duration_sec": 0, "policy_id": policy.id},
            ]
        }, headers=_device_auth_headers("test-device-token"))

        assert response.status_code == 201
        data = response.json()
        assert len(data) == 2

        count = db_session.query(Event).filter(Event.device_id == device.id).count()
        assert count == 2


class TestEventRetrieval:
    """GET /events (Dashboard)."""

    def test_list_events_ownership(self, client, db_session, test_parent, test_child):
        device = _make_device(db_session, test_child)
        policy = _make_policy(db_session, test_child)
        for i in range(3):
            ev = Event(
                ts=datetime.now(timezone.utc), device_id=device.id, child_id=test_child.id,
                type="app_start", subject=f"App{i}", duration_sec=i, policy_id=policy.id,
            )
            db_session.add(ev)
        db_session.commit()

        headers = _parent_headers(client, db_session, test_child)
        response = client.get(f"/events?child_id={test_child.id}", headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert data["total"] == 3
        assert len(data["events"]) == 3

    def test_list_events_other_parent_404(self, client, db_session, test_parent, test_child):
        # Register a second parent
        client.post("/auth/register", json={
            "full_name": "Other Parent", "email": "other-parent@example.com",
            "password": "OtherPass123", "confirm_password": "OtherPass123",
            "consent_accepted": True,
        }, headers={"Origin": ALLOWED_ORIGIN})
        csrf = client.cookies.get("ogk_csrf", "")
        other_headers = {"Origin": ALLOWED_ORIGIN, "X-CSRF-Token": csrf}

        response = client.get(f"/events?child_id={test_child.id}", headers=other_headers)
        assert response.status_code == 404

    def test_get_event_detail(self, client, db_session, test_parent, test_child):
        device = _make_device(db_session, test_child)
        policy = _make_policy(db_session, test_child)
        ev = Event(
            ts=datetime.now(timezone.utc), device_id=device.id, child_id=test_child.id,
            type="app_start", subject="Chrome", duration_sec=5, policy_id=policy.id,
        )
        db_session.add(ev)
        db_session.commit()
        db_session.refresh(ev)

        headers = _parent_headers(client, db_session, test_child)
        response = client.get(f"/events/{ev.id}?child_id={test_child.id}", headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert data["id"] == ev.id
        assert data["subject"] == "Chrome"

    def test_list_events_pagination_and_filter(self, client, db_session, test_parent, test_child):
        device = _make_device(db_session, test_child)
        policy = _make_policy(db_session, test_child)
        for i in range(5):
            db_session.add(Event(
                ts=datetime.now(timezone.utc), device_id=device.id, child_id=test_child.id,
                type="app_start" if i < 3 else "domain_query", subject=f"S{i}",
                duration_sec=i, policy_id=policy.id,
            ))
        db_session.commit()

        headers = _parent_headers(client, db_session, test_child)
        response = client.get(
            f"/events?child_id={test_child.id}&type=domain_query&page=1&page_size=2",
            headers=headers,
        )
        assert response.status_code == 200
        data = response.json()
        assert data["total"] == 2
        assert len(data["events"]) == 2
        for e in data["events"]:
            assert e["type"] == "domain_query"
