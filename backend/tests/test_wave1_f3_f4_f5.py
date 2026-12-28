"""Wave 1 (F3 + F4 + F5) comprehensive backend security & feature tests."""

from __future__ import annotations

import asyncio
import csv
import io
import json
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import pytest
from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.core.crypto import encrypt_sensitive
from backend.app.main import RESERVED_API_PREFIXES, RESERVED_SPA_PREFIXES, app
from backend.app.models import (
    AccessRequest,
    AuditLog,
    Child,
    Command,
    Device,
    Event,
    PairingCode,
    Parent,
    Policy,
    Session as SessionModel,
)
from backend.app.services.auth import _hash_token, hash_password
from backend.app.services.retention import RetentionScheduler

ALLOWED_ORIGIN = "http://localhost:5173"


def _register_parent(client: TestClient, email: str, password: str = "ParentPass123!", full_name: str = "Parent User") -> dict:
    resp = client.post(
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
    assert resp.status_code == 201, resp.text
    csrf = client.cookies.get("ogk_csrf", "")
    return {"Origin": ALLOWED_ORIGIN, "X-CSRF-Token": csrf}


def _login_user(client: TestClient, email: str, password: str) -> dict:
    resp = client.post(
        "/auth/login",
        json={"email": email, "password": password},
        headers={"Origin": ALLOWED_ORIGIN},
    )
    assert resp.status_code == 200, resp.text
    csrf = client.cookies.get("ogk_csrf", "")
    return {"Origin": ALLOWED_ORIGIN, "X-CSRF-Token": csrf}


def _create_child(client: TestClient, headers: dict, name: str = "Minh", age: int = 10) -> dict:
    resp = client.post("/children", json={"name": name, "age": age}, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()


# ---------------------------------------------------------------------------
# 1. F5 — Child-View Provisioning, Listing, Revocation & Inactive Rejection
# ---------------------------------------------------------------------------


class TestChildViewProvisioningAndRevocation:
    def test_provision_list_login_revoke_and_immediate_401(self, client, db_session):
        headers = _register_parent(client, "cv-parent@example.com")
        child = _create_child(client, headers, name="Be An", age=10)
        child_id = child["id"]

        # Role escalation & parent_id spoofing fields are ignored; server forces role="child-view"
        prov_resp = client.post(
            f"/children/{child_id}/child-view",
            json={
                "email": "be.an@example.com",
                "password": "ChildViewPass123!",
                "full_name": "Be An View",
                "role": "admin",
                "parent_id": "forged-parent-id",
            },
            headers=headers,
        )
        assert prov_resp.status_code == 201, prov_resp.text
        created = prov_resp.json()
        assert created["email"] == "be.an@example.com"
        assert created["full_name"] == "Be An View"
        assert created["role"] == "child-view"
        assert created["child_id"] == child_id
        assert created["is_active"] is True
        assert "password_hash" not in created
        account_id = created["id"]

        # Duplicate email rejected with 409 Conflict
        dup_resp = client.post(
            f"/children/{child_id}/child-view",
            json={"email": "BE.AN@example.com", "password": "AnotherPass123!"},
            headers=headers,
        )
        assert dup_resp.status_code == 409

        # Audit log recorded for provision_child_view
        audit_prov = db_session.execute(
            select(AuditLog).where(
                AuditLog.action == "provision_child_view",
                AuditLog.child_id == child_id,
            )
        ).scalars().all()
        assert len(audit_prov) == 1

        # List child-view accounts (never exposes password_hash)
        list_resp = client.get(f"/children/{child_id}/child-view", headers=headers)
        assert list_resp.status_code == 200
        accounts = list_resp.json()["accounts"]
        assert len(accounts) == 1
        assert accounts[0]["id"] == account_id
        assert "password_hash" not in accounts[0]

        # Login as child-view on separate TestClient
        with TestClient(app) as cv_client:
            cv_headers = _login_user(cv_client, "be.an@example.com", "ChildViewPass123!")
            me_resp = cv_client.get("/auth/me")
            assert me_resp.status_code == 200
            assert me_resp.json()["user"]["role"] == "child-view"

            # child-view can read assigned child
            assert cv_client.get(f"/children/{child_id}").status_code == 200

            # child-view cannot mutate or manage child-view accounts (403)
            assert cv_client.post(
                "/children", json={"name": "Hack", "age": 8}, headers=cv_headers
            ).status_code == 403
            assert cv_client.post(
                f"/children/{child_id}/child-view",
                json={"email": "nested@example.com", "password": "NestedPass123!"},
                headers=cv_headers,
            ).status_code == 403
            assert cv_client.get(f"/children/{child_id}/child-view").status_code == 403
            assert cv_client.delete(
                f"/children/{child_id}/child-view/{account_id}", headers=cv_headers
            ).status_code == 403
            assert cv_client.delete(f"/children/{child_id}", headers=cv_headers).status_code == 403

            # Parent revokes child-view account
            rev_resp = client.delete(
                f"/children/{child_id}/child-view/{account_id}",
                headers=headers,
            )
            assert rev_resp.status_code == 200
            assert rev_resp.json() == {"revoked": True, "account_id": account_id}

            # Verify DB sessions deleted and account deactivated
            remaining_sessions = db_session.execute(
                select(SessionModel).where(SessionModel.user_id == account_id)
            ).scalars().all()
            assert remaining_sessions == []
            cv_account = db_session.get(Parent, account_id)
            assert cv_account is not None and cv_account.is_active is False

            # Audit log recorded for revoke_child_view
            audit_rev = db_session.execute(
                select(AuditLog).where(
                    AuditLog.action == "revoke_child_view",
                    AuditLog.child_id == child_id,
                )
            ).scalars().all()
            assert len(audit_rev) == 1

            # Existing child-view cookie is immediately rejected with 401
            assert cv_client.get("/auth/me").status_code == 401
            assert cv_client.get(f"/children/{child_id}").status_code == 401

            # Re-login from a fresh browser client must also fail with 401
            with TestClient(app) as fresh_cv:
                relogin = fresh_cv.post(
                    "/auth/login",
                    json={"email": "be.an@example.com", "password": "ChildViewPass123!"},
                    headers={"Origin": ALLOWED_ORIGIN},
                )
                assert relogin.status_code == 401

    def test_cross_parent_child_view_idor_returns_404(self, client, db_session):
        headers_a = _register_parent(client, "cv-a@example.com")
        child_a = _create_child(client, headers_a, name="Child A", age=9)
        prov = client.post(
            f"/children/{child_a['id']}/child-view",
            json={"email": "cv-of-a@example.com", "password": "ChildViewPass123!"},
            headers=headers_a,
        )
        assert prov.status_code == 201
        acc_id = prov.json()["id"]

        with TestClient(app) as client_b:
            headers_b = _register_parent(client_b, "cv-b@example.com")
            assert client_b.post(
                f"/children/{child_a['id']}/child-view",
                json={"email": "steal@example.com", "password": "StealPass123!"},
                headers=headers_b,
            ).status_code == 404
            assert client_b.get(f"/children/{child_a['id']}/child-view").status_code == 404
            assert client_b.delete(
                f"/children/{child_a['id']}/child-view/{acc_id}", headers=headers_b
            ).status_code == 404

    def test_inactive_parent_rejected_even_if_session_row_exists(self, client, db_session):
        _register_parent(client, "deact-parent@example.com")
        assert client.get("/auth/me").status_code == 200

        parent = db_session.execute(
            select(Parent).where(Parent.email == "deact-parent@example.com")
        ).scalar_one()
        # Deactivate directly WITHOUT deleting session rows
        parent.is_active = False
        db_session.commit()

        # Session row still exists, yet get_current_parent MUST reject with 401 immediately
        sess_count = db_session.query(SessionModel).filter(SessionModel.user_id == parent.id).count()
        assert sess_count >= 1
        assert client.get("/auth/me").status_code == 401


# ---------------------------------------------------------------------------
# 2. F5 — Admin System Status Authorization & Non-PII Guarantees
# ---------------------------------------------------------------------------


class TestAdminSystemStatus:
    def test_admin_prefix_reserved(self):
        assert "admin" in RESERVED_SPA_PREFIXES
        assert "admin" in RESERVED_API_PREFIXES

    def test_admin_system_status_rbac_and_no_pii(self, client, db_session):
        # Anonymous -> 401
        assert client.get("/admin/system-status").status_code == 401

        # Regular parent -> 403
        headers = _register_parent(client, "regular-parent@example.com", full_name="Secret Parent Name")
        child = _create_child(client, headers, name="Secret Child Name", age=11)
        assert client.get("/admin/system-status").status_code == 403

        # Provision child-view -> 403
        client.post(
            f"/children/{child['id']}/child-view",
            json={"email": "cv-admin-test@example.com", "password": "ChildViewPass123!"},
            headers=headers,
        )
        with TestClient(app) as cv_client:
            _login_user(cv_client, "cv-admin-test@example.com", "ChildViewPass123!")
            assert cv_client.get("/admin/system-status").status_code == 403

        # Create device + active policy + admin account
        db_session.add(
            Device(
                id="admin-test-dev",
                child_id=child["id"],
                name="Secret Laptop",
                device_token_hash=_hash_token("admin-dev-tok"),
                is_active=True,
            )
        )
        db_session.add(
            Policy(
                id="admin-test-pol",
                child_id=child["id"],
                name="Active Policy",
                version=1,
                is_active=True,
                weekday_limit_min=90,
                weekend_limit_min=150,
            )
        )
        admin = Parent(
            id="admin-user-1",
            email="sysadmin@example.com",
            password_hash=hash_password("AdminPass123!"),
            full_name="System Admin",
            role="admin",
            is_active=True,
            consent_accepted_at=datetime.now(timezone.utc),
        )
        db_session.add(admin)
        db_session.commit()

        with TestClient(app) as admin_client:
            _login_user(admin_client, "sysadmin@example.com", "AdminPass123!")
            resp = admin_client.get("/admin/system-status")
            assert resp.status_code == 200, resp.text
            data = resp.json()

            assert set(data.keys()) == {
                "parents_count",
                "children_count",
                "devices_count",
                "active_policies_count",
                "retention_scheduler_status",
            }
            assert data["parents_count"] >= 3
            assert data["children_count"] >= 1
            assert data["devices_count"] >= 1
            assert data["active_policies_count"] >= 1
            sched = data["retention_scheduler_status"]
            assert "running" in sched
            assert "last_run_at" in sched
            assert "last_deleted_count" in sched
            assert "interval_seconds" in sched

            # Ensure zero PII leaks anywhere in response payload
            serialized = json.dumps(data)
            assert "regular-parent@example.com" not in serialized
            assert "Secret Parent Name" not in serialized
            assert "Secret Child Name" not in serialized
            assert "Secret Laptop" not in serialized


# ---------------------------------------------------------------------------
# 3. F4 — Child-View Scoped Read-Only Audit Log & Redaction
# ---------------------------------------------------------------------------


class TestChildViewScopedAuditLogs:
    def test_child_view_sees_only_assigned_child_logs_redacted(self, client, db_session):
        headers_a = _register_parent(client, "audit-parent-a@example.com")
        child1 = _create_child(client, headers_a, name="Child One", age=10)
        child2 = _create_child(client, headers_a, name="Child Sibling", age=12)

        parent_a = db_session.execute(
            select(Parent).where(Parent.email == "audit-parent-a@example.com")
        ).scalar_one()

        # Provision child-view for child1
        prov = client.post(
            f"/children/{child1['id']}/child-view",
            json={"email": "cv-audit1@example.com", "password": "ChildViewPass123!"},
            headers=headers_a,
        )
        assert prov.status_code == 201

        # Insert an audit log authored by parent_a for child1 containing sensitive keys
        base_ts = datetime(2026, 12, 25, 12, 0, 0, tzinfo=timezone.utc)
        sensitive_old = {
            "name": "Old Name",
            "password": "leaked-password",
            "device_token": "leaked-token",
            "client_ip": "192.168.1.50",
            "nested": {"api_key": "k123", "secret": "s123", "code_hash": "h123", "safe": "ok"},
        }
        sensitive_new = {
            "name": "New Name",
            "description": "Homework mode",  # must NOT be stripped despite 'ip' substring
            "ip_address": "10.0.0.5",
            "ip": "10.0.0.6",
            "token": "abc",
        }
        log_child1 = AuditLog(
            parent_id=parent_a.id,
            child_id=child1["id"],
            actor="parent",
            action="policy_updated",
            target_type="policy",
            target_id="pol-1",
            old_value_encrypted=encrypt_sensitive(json.dumps(sensitive_old)),
            new_value_encrypted=encrypt_sensitive(json.dumps(sensitive_new)),
            ip_address="203.0.113.42",
            created_at=base_ts + timedelta(seconds=10),
        )
        log_sibling = AuditLog(
            parent_id=parent_a.id,
            child_id=child2["id"],
            actor="parent",
            action="policy_updated",
            target_type="policy",
            target_id="pol-sib",
            new_value_encrypted=encrypt_sensitive(json.dumps({"name": "Sibling Secret"})),
            ip_address="203.0.113.43",
            created_at=base_ts + timedelta(seconds=20),
        )
        db_session.add_all([log_child1, log_sibling])
        db_session.commit()
        db_session.refresh(log_child1)
        db_session.refresh(log_sibling)

        # Create another family B with its own child and audit log
        with TestClient(app) as client_b:
            headers_b = _register_parent(client_b, "audit-parent-b@example.com")
            child_b = _create_child(client_b, headers_b, name="Foreign Child", age=9)
            log_foreign = db_session.execute(
                select(AuditLog).where(AuditLog.child_id == child_b["id"])
            ).scalars().first()
            assert log_foreign is not None

        # Authenticate as child-view for child1
        with TestClient(app) as cv_client:
            _login_user(cv_client, "cv-audit1@example.com", "ChildViewPass123!")

            # Pagination capped at 100
            assert cv_client.get("/audit-logs?page_size=101").status_code == 422

            # Passing sibling or foreign child_id is blocked (403)
            assert cv_client.get(f"/audit-logs?child_id={child2['id']}").status_code == 403
            assert cv_client.get(f"/audit-logs?child_id={child_b['id']}").status_code == 403

            # Scoped list returns parent_a's logs for child1 ONLY, with IP & sensitive keys redacted
            list_resp = cv_client.get("/audit-logs")
            assert list_resp.status_code == 200
            logs = list_resp.json()["logs"]
            assert len(logs) >= 2
            assert all(entry["child_id"] == child1["id"] for entry in logs)
            assert all(entry["ip_address"] is None for entry in logs)
            assert not any(entry["id"] == log_sibling.id for entry in logs)
            assert not any(entry["id"] == log_foreign.id for entry in logs)

            # Verify detail endpoint for own child log redacts sensitive keys & IP
            detail_resp = cv_client.get(f"/audit-logs/{log_child1.id}")
            assert detail_resp.status_code == 200
            detail = detail_resp.json()
            assert detail["ip_address"] is None
            assert detail["old_value"] == {"name": "Old Name", "nested": {"safe": "ok"}}
            assert detail["new_value"] == {"name": "New Name", "description": "Homework mode"}

            # Detail endpoint returns 404 for sibling and foreign family logs
            assert cv_client.get(f"/audit-logs/{log_sibling.id}").status_code == 404
            assert cv_client.get(f"/audit-logs/{log_foreign.id}").status_code == 404


# ---------------------------------------------------------------------------
# 4. F3 — Automatic 90-Day Retention Background Scheduler
# ---------------------------------------------------------------------------


class TestRetentionScheduler:
    def test_scheduler_deletes_gt_90d_keeps_lt_90d_lock_and_recovery(self, engine, db_session):
        parent = Parent(
            id="ret-parent",
            email="ret@example.com",
            password_hash="hash",
            full_name="Ret Parent",
        )
        child = Child(id="ret-child", parent_id=parent.id, name="Ret Child", age=10)
        device = Device(
            id="ret-dev",
            child_id=child.id,
            name="Ret Dev",
            device_token_hash=_hash_token("ret-tok"),
        )
        policy = Policy(
            id="ret-pol",
            child_id=child.id,
            name="Ret Pol",
            version=1,
            is_active=True,
            weekday_limit_min=90,
            weekend_limit_min=150,
        )
        db_session.add_all([parent, child, device, policy])
        db_session.commit()

        now = datetime.now(timezone.utc)
        # 5 expired events (> 90 days) and 2 recent events (< 90 days)
        for i in range(5):
            db_session.add(
                Event(
                    ts=now - timedelta(days=91 + i),
                    device_id=device.id,
                    child_id=child.id,
                    type="app_start",
                    subject=f"ExpiredApp{i}",
                    duration_sec=30,
                    policy_id=policy.id,
                )
            )
        for j in range(2):
            db_session.add(
                Event(
                    ts=now - timedelta(days=10 + j),
                    device_id=device.id,
                    child_id=child.id,
                    type="app_start",
                    subject=f"RecentApp{j}",
                    duration_sec=30,
                    policy_id=policy.id,
                )
            )
        db_session.commit()

        scheduler = RetentionScheduler(
            session_factory=lambda: Session(engine),
            retention_days=90,
            interval_seconds=60,
            batch_size=2,  # force multi-batch deletion
        )

        # Run once and verify batched deletion + status
        deleted = asyncio.run(scheduler.run_once())
        assert deleted == 5
        status_info = scheduler.get_status()
        assert status_info["last_deleted_count"] == 5
        assert status_info["last_run_at"] is not None
        assert status_info["interval_seconds"] == 60
        assert status_info["running"] is False

        with Session(engine) as check_db:
            remaining = check_db.query(Event).filter(Event.child_id == child.id).count()
            assert remaining == 2

        # Verify asyncio.Lock prevents overlapping concurrent runs
        active = 0
        max_active = 0
        calls = 0
        gate = threading.Event()

        def slow_run_sync() -> int:
            nonlocal active, max_active, calls
            active += 1
            calls += 1
            max_active = max(max_active, active)
            gate.wait(timeout=0.3)
            time.sleep(0.05)
            active -= 1
            return 3

        lock_scheduler = RetentionScheduler(
            session_factory=lambda: Session(engine),
            retention_days=90,
            interval_seconds=60,
        )
        lock_scheduler._run_sync = slow_run_sync  # type: ignore[method-assign]

        async def test_concurrency():
            t1 = asyncio.create_task(lock_scheduler.run_once())
            await asyncio.sleep(0.02)
            t2 = asyncio.create_task(lock_scheduler.run_once())
            gate.set()
            r1, r2 = await asyncio.gather(t1, t2)
            return r1, r2

        r1, r2 = asyncio.run(test_concurrency())
        assert max_active == 1
        assert calls == 1
        assert (r1, r2) == (3, 0)

        # Verify transient error recovery (catches exception, next run succeeds)
        attempts = {"n": 0}

        def flaky_sync() -> int:
            attempts["n"] += 1
            if attempts["n"] == 1:
                raise RuntimeError("transient sqlite busy")
            return 7

        flaky_scheduler = RetentionScheduler(
            session_factory=lambda: Session(engine),
            retention_days=90,
            interval_seconds=60,
        )
        flaky_scheduler._run_sync = flaky_sync  # type: ignore[method-assign]
        first = asyncio.run(flaky_scheduler.run_once())
        assert first == 0
        assert flaky_scheduler.get_status()["last_error"] == "RuntimeError"

        second = asyncio.run(flaky_scheduler.run_once())
        assert second == 7
        assert flaky_scheduler.get_status()["last_error"] is None
        assert flaky_scheduler.get_status()["last_deleted_count"] == 7

        # Verify start() immediate catch-up & stop() clean shutdown
        async def test_lifecycle():
            flaky_scheduler.start()
            await asyncio.sleep(0.05)
            assert flaky_scheduler.get_status()["running"] is True
            await flaky_scheduler.stop()
            assert flaky_scheduler.get_status()["running"] is False

        asyncio.run(test_lifecycle())


# ---------------------------------------------------------------------------
# 5. F3 — Complete Atomic Child Deletion (Device & Child-View Revocation)
# ---------------------------------------------------------------------------


class TestCompleteChildDeletion:
    def test_delete_child_revokes_devices_and_child_view_sessions_atomically(self, client, db_session):
        headers = _register_parent(client, "delchild@example.com")
        child = _create_child(client, headers, name="To Delete", age=10)
        child_id = child["id"]

        # Provision child-view and log it in
        prov = client.post(
            f"/children/{child_id}/child-view",
            json={"email": "cv-del@example.com", "password": "ChildViewPass123!"},
            headers=headers,
        )
        assert prov.status_code == 201
        cv_id = prov.json()["id"]

        # Create device, policy, event, command, pairing code, access request
        raw_device_token = "del-child-device-token-secret"
        device = Device(
            id="del-dev-1",
            child_id=child_id,
            name="Kid PC",
            device_token_hash=_hash_token(raw_device_token),
            refresh_token_hash=_hash_token("del-refresh-tok"),
            is_active=True,
        )
        policy = Policy(
            id="del-pol-1",
            child_id=child_id,
            name="Del Pol",
            version=1,
            is_active=True,
            weekday_limit_min=90,
            weekend_limit_min=150,
        )
        db_session.add_all([device, policy])
        db_session.flush()
        db_session.add(
            Event(
                ts=datetime.now(timezone.utc),
                device_id=device.id,
                child_id=child_id,
                type="app_start",
                subject="Chrome",
                duration_sec=60,
                policy_id=policy.id,
            )
        )
        db_session.add(
            Command(
                id="del-cmd-1",
                device_id=device.id,
                command_type="lock",
                status="pending",
                parameters_json={},
            )
        )
        db_session.add(
            AccessRequest(
                id="del-ar-1",
                child_id=child_id,
                device_id=device.id,
                request_type="extra_time",
                requested_value="15",
                reason="homework",
                status="pending",
            )
        )
        parent = db_session.execute(
            select(Parent).where(Parent.email == "delchild@example.com")
        ).scalar_one()
        db_session.add(
            PairingCode(
                parent_id=parent.id,
                child_id=child_id,
                device_name="Kid PC 2",
                code_hash="dummy-hash-del",
                expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
            )
        )
        db_session.commit()

        with TestClient(app) as cv_client:
            _login_user(cv_client, "cv-del@example.com", "ChildViewPass123!")
            assert cv_client.get("/auth/me").status_code == 200

            # Device works before child deletion
            hb_before = client.post(
                "/heartbeat",
                json={"policy_version": 1},
                headers={"Authorization": f"Bearer {raw_device_token}"},
            )
            assert hb_before.status_code == 200

            # Delete child
            del_resp = client.delete(f"/children/{child_id}", headers=headers)
            assert del_resp.status_code == 204

            # Old device Bearer token immediately rejected (401)
            hb_after = client.post(
                "/heartbeat",
                json={"policy_version": 1},
                headers={"Authorization": f"Bearer {raw_device_token}"},
            )
            assert hb_after.status_code == 401

            # Old child-view session immediately rejected (401)
            assert cv_client.get("/auth/me").status_code == 401

            # DB records cleanly removed & child_deleted audit log persisted
            db_session.expire_all()
            assert db_session.get(Child, child_id) is None
            assert db_session.get(Device, device.id) is None
            assert db_session.query(Event).filter(Event.child_id == child_id).count() == 0
            assert db_session.query(Command).filter(Command.device_id == device.id).count() == 0
            assert db_session.query(Policy).filter(Policy.child_id == child_id).count() == 0
            assert db_session.query(PairingCode).filter(PairingCode.child_id == child_id).count() == 0
            assert db_session.query(AccessRequest).filter(AccessRequest.child_id == child_id).count() == 0
            assert db_session.query(SessionModel).filter(SessionModel.user_id == cv_id).count() == 0
            cv_acc = db_session.get(Parent, cv_id)
            assert cv_acc is not None and cv_acc.is_active is False

            del_audit = db_session.execute(
                select(AuditLog).where(
                    AuditLog.action == "child_deleted",
                    AuditLog.child_id == child_id,
                )
            ).scalars().all()
            assert len(del_audit) == 1


# ---------------------------------------------------------------------------
# 6. F3 — Explicit wipe_cache Command, Offline Delivery & Idempotent ACK
# ---------------------------------------------------------------------------


class TestWipeCacheCommandLifecycle:
    def test_wipe_cache_blocks_ingest_offline_pending_idempotent_ack_and_audit_child_id(self, client, db_session):
        headers = _register_parent(client, "wipe-parent@example.com")
        child = _create_child(client, headers, name="Wipe Child", age=9)
        child_id = child["id"]

        raw_token = "wipe-dev-token-123"
        device = Device(
            id="wipe-dev-1",
            child_id=child_id,
            name="Wipe Laptop",
            device_token_hash=_hash_token(raw_token),
            is_active=True,
        )
        policy = Policy(
            id="wipe-pol-1",
            child_id=child_id,
            name="Wipe Pol",
            version=1,
            is_active=True,
            weekday_limit_min=90,
            weekend_limit_min=150,
        )
        db_session.add_all([device, policy])
        db_session.commit()

        # Issue explicit wipe_cache command
        cmd_resp = client.post(
            f"/devices/{device.id}/commands",
            json={"child_id": child_id, "command": "wipe_cache"},
            headers=headers,
        )
        assert cmd_resp.status_code == 200, cmd_resp.text

        db_session.refresh(device)
        assert device.pending_data_wipe_at is not None

        # Event ingest is blocked with 409 while wipe is pending
        ev_payload = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "device_id": device.id,
            "child_id": child_id,
            "type": "app_start",
            "subject": "Chrome",
            "duration_sec": 10,
            "policy_id": policy.id,
        }
        blocked_ev = client.post(
            "/events",
            json=ev_payload,
            headers={"Authorization": f"Bearer {raw_token}"},
        )
        assert blocked_ev.status_code == 409

        # Offline agent picks up pending wipe_cache command on next heartbeat
        hb = client.post(
            "/heartbeat",
            json={"policy_version": 1},
            headers={"Authorization": f"Bearer {raw_token}"},
        )
        assert hb.status_code == 200
        hb_data = hb.json()
        assert hb_data["pending_data_wipe_at"] is not None
        wipe_cmds = [c for c in hb_data["commands"] if c["command_type"] == "wipe_cache"]
        assert len(wipe_cmds) == 1
        cmd_id = wipe_cmds[0]["id"]

        # First ACK succeeds, clears pending_data_wipe_at, sets data_wipe_completed_at, logs child_id=device.child_id
        ack1 = client.post(
            f"/commands/{cmd_id}/ack",
            headers={"Authorization": f"Bearer {raw_token}"},
        )
        assert ack1.status_code == 200
        assert ack1.json()["status"] == "acknowledged"

        db_session.refresh(device)
        assert device.pending_data_wipe_at is None
        assert device.data_wipe_completed_at is not None

        ack_log = db_session.execute(
            select(AuditLog).where(
                AuditLog.action == "command_acknowledged",
                AuditLog.target_id == cmd_id,
            )
        ).scalar_one()
        assert ack_log.child_id == child_id
        assert ack_log.child_id != device.id

        # Duplicate ACK is idempotent (returns 200 OK instead of 422)
        ack2 = client.post(
            f"/commands/{cmd_id}/ack",
            headers={"Authorization": f"Bearer {raw_token}"},
        )
        assert ack2.status_code == 200
        assert ack2.json()["status"] == "acknowledged"
        assert ack2.json()["id"] == cmd_id

        # Event ingest succeeds again after wipe ACK
        ok_ev = client.post(
            "/events",
            json=ev_payload,
            headers={"Authorization": f"Bearer {raw_token}"},
        )
        assert ok_ev.status_code == 201

    def test_delete_child_data_enqueues_idempotent_wipe_cache_command(self, client, db_session):
        headers = _register_parent(client, "wipe-report@example.com")
        child = _create_child(client, headers, name="Wipe Report Child", age=10)
        child_id = child["id"]

        active_dev = Device(
            id="wipe-rep-active",
            child_id=child_id,
            name="Active Dev",
            device_token_hash=_hash_token("active-wipe-tok"),
            is_active=True,
        )
        inactive_dev = Device(
            id="wipe-rep-inactive",
            child_id=child_id,
            name="Inactive Dev",
            device_token_hash=_hash_token("inactive-wipe-tok"),
            is_active=False,
        )
        db_session.add_all([active_dev, inactive_dev])
        db_session.commit()

        # First delete data -> creates 1 pending wipe_cache command for active device only
        r1 = client.delete(f"/reports/children/{child_id}/data", headers=headers)
        assert r1.status_code == 200
        cmds_after_1 = db_session.execute(
            select(Command).where(Command.command_type == "wipe_cache")
        ).scalars().all()
        assert len(cmds_after_1) == 1
        assert cmds_after_1[0].device_id == active_dev.id

        # Calling delete data again skips duplicate pending wipe_cache command
        r2 = client.delete(f"/reports/children/{child_id}/data", headers=headers)
        assert r2.status_code == 200
        cmds_after_2 = db_session.execute(
            select(Command).where(Command.command_type == "wipe_cache")
        ).scalars().all()
        assert len(cmds_after_2) == 1


# ---------------------------------------------------------------------------
# 7. F3/F4 — CSV Export, Policy 409 Concurrency & Heartbeat paused_until
# ---------------------------------------------------------------------------


class TestCsvExportPolicyConcurrencyAndHeartbeatPause:
    def test_export_csv_bom_formula_neutralization_and_access_control(self, client, db_session):
        headers_a = _register_parent(client, "csv-parent-a@example.com")
        child_a = _create_child(client, headers_a, name="=SUM(1,2)", age=10)
        child_id = child_a["id"]

        device = Device(
            id="csv-dev-1",
            child_id=child_id,
            name="CSV Dev",
            device_token_hash=_hash_token("csv-tok"),
            is_active=True,
        )
        policy = Policy(
            id="csv-pol-1",
            child_id=child_id,
            name="CSV Pol",
            version=1,
            is_active=True,
            weekday_limit_min=90,
            weekend_limit_min=150,
        )
        db_session.add_all([device, policy])
        db_session.flush()

        now = datetime.now(timezone.utc)
        db_session.add_all(
            [
                Event(
                    ts=now - timedelta(hours=1),
                    device_id=device.id,
                    child_id=child_id,
                    type="app_start",
                    subject="=CMD|' /C calc'!A0",
                    duration_sec=120,
                    policy_id=policy.id,
                ),
                Event(
                    ts=now - timedelta(hours=2),
                    device_id=device.id,
                    child_id=child_id,
                    type="domain_query",
                    subject="+1+1",
                    duration_sec=0,
                    policy_id=policy.id,
                ),
                Event(
                    ts=now - timedelta(days=40),
                    device_id=device.id,
                    child_id=child_id,
                    type="app_start",
                    subject="OldOutside7Days",
                    duration_sec=60,
                    policy_id=policy.id,
                ),
            ]
        )
        db_session.commit()

        # days bounds enforced (1..90)
        assert client.get(f"/reports/export/csv?child_id={child_id}&days=0").status_code == 422
        assert client.get(f"/reports/export/csv?child_id={child_id}&days=91").status_code == 422

        # Parent export (7 days)
        resp = client.get(f"/reports/export/csv?child_id={child_id}&days=7")
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/csv")
        assert f'filename="openguard-report-{child_id}.csv"' in resp.headers["content-disposition"]
        # UTF-8 BOM present
        assert resp.content.startswith(b"\xef\xbb\xbf")

        text = resp.content.decode("utf-8-sig")
        rows = list(csv.reader(io.StringIO(text)))
        assert len(rows) == 3  # header + 2 events within 7 days (40d event excluded)
        assert rows[0] == ["timestamp", "child_name", "device_id", "type", "subject", "duration_sec"]
        # Formula prefixes neutralized with leading single quote
        subjects = {r[4] for r in rows[1:]}
        assert "'=CMD|' /C calc'!A0" in subjects
        assert "'+1+1" in subjects
        assert all(r[1] == "'=SUM(1,2)" for r in rows[1:])

        # Child-view can export its own child, blocked (403) on another child
        client.post(
            f"/children/{child_id}/child-view",
            json={"email": "cv-csv@example.com", "password": "ChildViewPass123!"},
            headers=headers_a,
        )
        child_sib = _create_child(client, headers_a, name="Sibling", age=8)
        with TestClient(app) as cv_client:
            _login_user(cv_client, "cv-csv@example.com", "ChildViewPass123!")
            assert cv_client.get(f"/reports/export/csv?child_id={child_id}&days=7").status_code == 200
            assert cv_client.get(f"/reports/export/csv?child_id={child_sib['id']}&days=7").status_code == 403

        # Cross-parent IDOR returns 404
        with TestClient(app) as client_b:
            _register_parent(client_b, "csv-parent-b@example.com")
            assert client_b.get(f"/reports/export/csv?child_id={child_id}&days=7").status_code == 404

    def test_policy_version_conflict_returns_409(self, client, db_session):
        headers = _register_parent(client, "pol-409@example.com")
        child = _create_child(client, headers, name="Pol Child", age=10)
        child_id = child["id"]

        payload = {
            "name": "Concurrent Policy",
            "weekday_limit_min": 90,
            "weekend_limit_min": 120,
            "group_limits": {
                "study_unlimited": True,
                "study_min": 0,
                "games_min": 60,
                "entertainment_min": 60,
            },
            "schedule_matrix": [[1] * 48 for _ in range(7)],
        }

        conflict_err = IntegrityError(
            "INSERT INTO policies ...",
            {},
            Exception("UNIQUE constraint failed: policies.child_id, policies.version"),
        )
        real_commit = db_session.commit

        def fail_on_policy_insert():
            if any(isinstance(obj, Policy) for obj in db_session.new):
                raise conflict_err
            return real_commit()

        with patch.object(db_session, "commit", side_effect=fail_on_policy_insert):
            resp = client.post(f"/children/{child_id}/policies", json=payload, headers=headers)
        assert resp.status_code == 409
        assert resp.json()["detail"] == "Policy version conflict; please retry"

    def test_heartbeat_paused_until_active_and_auto_cleared_when_expired(self, client, db_session):
        headers = _register_parent(client, "hb-pause@example.com")
        child = _create_child(client, headers, name="Pause Child", age=10)
        child_id = child["id"]

        raw_token = "pause-dev-token"
        device = Device(
            id="pause-dev-1",
            child_id=child_id,
            name="Pause Dev",
            device_token_hash=_hash_token(raw_token),
            is_active=True,
        )
        db_session.add(device)
        db_session.commit()

        # Extra attempt to extend beyond 2h rejected by schema (extra="forbid")
        bad_cmd = client.post(
            f"/devices/{device.id}/commands",
            json={"child_id": child_id, "command": "pause_2h", "hours": 10},
            headers=headers,
        )
        assert bad_cmd.status_code == 422

        # Issue pause_2h -> strictly capped at now + 2h
        before = datetime.now(timezone.utc)
        ok_cmd = client.post(
            f"/devices/{device.id}/commands",
            json={"child_id": child_id, "command": "pause_2h"},
            headers=headers,
        )
        assert ok_cmd.status_code == 200
        after = datetime.now(timezone.utc)

        db_session.refresh(device)
        assert device.paused_until is not None
        assert device.paused_until <= after + timedelta(hours=2, seconds=2)
        assert device.paused_until >= before + timedelta(hours=2) - timedelta(seconds=2)

        # Heartbeat returns active paused_until
        hb_active = client.post(
            "/heartbeat",
            json={"policy_version": 0},
            headers={"Authorization": f"Bearer {raw_token}"},
        )
        assert hb_active.status_code == 200
        assert hb_active.json()["paused_until"] is not None

        # Simulate expired pause (in the past) -> heartbeat auto-clears to None
        device.paused_until = datetime.now(timezone.utc) - timedelta(minutes=1)
        db_session.commit()

        hb_expired = client.post(
            "/heartbeat",
            json={"policy_version": 0},
            headers={"Authorization": f"Bearer {raw_token}"},
        )
        assert hb_expired.status_code == 200
        assert hb_expired.json()["paused_until"] is None

        db_session.refresh(device)
        assert device.paused_until is None


# ---------------------------------------------------------------------------
# 8. Alembic Migration Upgrade / Downgrade Safety
# ---------------------------------------------------------------------------


class TestWave1AlembicMigration:
    def test_upgrade_downgrade_upgrade_wipe_cache_migration(self, tmp_path: Path, monkeypatch):
        db_path = tmp_path / "alembic_wave1.db"
        db_url = f"sqlite:///{db_path.as_posix()}"
        monkeypatch.setenv("DATABASE_URL", db_url)

        backend_dir = Path(__file__).resolve().parents[1]
        alembic_ini = backend_dir / "alembic.ini"
        cfg = AlembicConfig(str(alembic_ini))
        cfg.set_main_option("script_location", str(backend_dir / "alembic"))
        cfg.set_main_option("sqlalchemy.url", db_url)

        alembic_command.upgrade(cfg, "l3m4n5o6p7q8")
        eng = create_engine(db_url)
        try:
            cols = {c["name"] for c in inspect(eng).get_columns("devices")}
            assert "data_wipe_completed_at" in cols
        finally:
            eng.dispose()

        alembic_command.downgrade(cfg, "k2l3m4n5o6p7_relax_event_subject_nullable")
        eng = create_engine(db_url)
        try:
            cols = {c["name"] for c in inspect(eng).get_columns("devices")}
            assert "data_wipe_completed_at" not in cols
        finally:
            eng.dispose()

        alembic_command.upgrade(cfg, "l3m4n5o6p7q8")
        eng = create_engine(db_url)
        try:
            cols = {c["name"] for c in inspect(eng).get_columns("devices")}
            assert "data_wipe_completed_at" in cols
        finally:
            eng.dispose()
