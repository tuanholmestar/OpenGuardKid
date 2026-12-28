"""Wave 2A (F1 App Group Budgets + F1 Reward Tasks + F5 RFC 6238 TOTP 2FA) test suite."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import Session

from backend.app.core.crypto import decrypt_sensitive
from backend.app.main import app
from backend.app.models import (
    AppGroup,
    AppGroupItem,
    AuditLog,
    Child,
    Device,
    Event,
    Parent,
    Policy,
    RewardTask,
)
from backend.app.services.auth import _hash_token
from backend.app.services.totp import (
    build_otpauth_uri,
    generate_totp_code,
    generate_totp_secret,
    verify_totp_code,
)
from backend.scripts.seed_demo import check_alembic_stamp_needed

ALLOWED_ORIGIN = "http://localhost:5173"


def _register_parent(
    client: TestClient,
    email: str,
    password: str = "ParentPass123!",
    full_name: str = "Parent User",
) -> dict[str, str]:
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


def _login(
    client: TestClient,
    email: str,
    password: str,
    totp_code: str | None = None,
):
    payload: dict = {"email": email, "password": password}
    if totp_code is not None:
        payload["totp_code"] = totp_code
    return client.post(
        "/auth/login",
        json=payload,
        headers={"Origin": ALLOWED_ORIGIN},
    )


def _create_child(client: TestClient, headers: dict[str, str], name: str = "Be Minh", age: int = 10) -> dict:
    resp = client.post("/children", json={"name": name, "age": age}, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _provision_child_view(
    client: TestClient,
    headers: dict[str, str],
    child_id: str,
    email: str,
    password: str = "ChildViewPass123!",
) -> dict:
    resp = client.post(
        f"/children/{child_id}/child-view",
        json={"email": email, "password": password},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


# ---------------------------------------------------------------------------
# 1. Alembic Migration Reversibility (upgrade head -> downgrade -1 -> upgrade head)
# ---------------------------------------------------------------------------


class TestWave2AlembicMigration:
    def test_alembic_upgrade_downgrade_reupgrade_and_seed_stamp_detection(
        self, tmp_path: Path, monkeypatch
    ):
        db_file = tmp_path / "wave2_migration.db"
        db_url = f"sqlite:///{db_file.as_posix()}"
        monkeypatch.setenv("DATABASE_URL", db_url)

        backend_dir = Path(__file__).resolve().parents[1]
        alembic_ini = backend_dir / "alembic.ini"
        cfg = AlembicConfig(str(alembic_ini))
        cfg.set_main_option("script_location", str(backend_dir / "alembic"))
        cfg.set_main_option("sqlalchemy.url", db_url)

        # Upgrade to head (m4n5o6p7q8r9)
        alembic_command.upgrade(cfg, "head")
        eng = create_engine(db_url)
        try:
            insp = inspect(eng)
            tables = set(insp.get_table_names())
            assert {"app_groups", "app_group_items", "reward_tasks"}.issubset(tables)

            parent_cols = {c["name"] for c in insp.get_columns("parents")}
            assert {
                "totp_enabled",
                "totp_recovery_codes_hash_json",
                "totp_last_used_step",
            }.issubset(parent_cols)

            item_uqs = {uq["name"] for uq in insp.get_unique_constraints("app_group_items")}
            assert "uq_app_group_items_child_app" in item_uqs
        finally:
            eng.dispose()

        # Downgrade -1 (back to l3m4n5o6p7q8)
        alembic_command.downgrade(cfg, "-1")
        eng = create_engine(db_url)
        try:
            insp = inspect(eng)
            tables = set(insp.get_table_names())
            assert "app_groups" not in tables
            assert "app_group_items" not in tables
            assert "reward_tasks" not in tables
            parent_cols = {c["name"] for c in insp.get_columns("parents")}
            assert "totp_enabled" not in parent_cols
            assert "totp_recovery_codes_hash_json" not in parent_cols
            assert "totp_last_used_step" not in parent_cols

            # Drop alembic_version to verify seed_demo detects l3m4n5o6p7q8 cleanly
            with eng.begin() as conn:
                conn.exec_driver_sql("DROP TABLE alembic_version")
        finally:
            eng.dispose()

        assert check_alembic_stamp_needed(db_url) == "l3m4n5o6p7q8"

        # Stamp l3m4n5o6p7q8 and re-upgrade to head
        alembic_command.stamp(cfg, "l3m4n5o6p7q8")
        alembic_command.upgrade(cfg, "head")
        eng = create_engine(db_url)
        try:
            insp = inspect(eng)
            tables = set(insp.get_table_names())
            assert {"app_groups", "app_group_items", "reward_tasks"}.issubset(tables)
            parent_cols = {c["name"] for c in insp.get_columns("parents")}
            assert "totp_enabled" in parent_cols
        finally:
            eng.dispose()


# ---------------------------------------------------------------------------
# 2. F1 — App Group Budgets API & Agent Endpoint
# ---------------------------------------------------------------------------


class TestAppGroupBudgets:
    def test_crud_conflicts_unlimited_usage_idor_and_agent_endpoint(self, client, db_session):
        headers_a = _register_parent(client, "ag-parent-a@example.com")
        child_a = _create_child(client, headers_a, name="Minh", age=10)
        child_a_id = child_a["id"]

        # Create limited Games group (normalized lowercase identifiers)
        create_games = client.post(
            f"/children/{child_a_id}/app-groups",
            json={
                "name": "Games",
                "description": "PC gaming budget",
                "daily_limit_min": 45,
                "items": [
                    {"app_identifier": "  STEAM.EXE ", "display_name": "Steam"},
                    {"app_identifier": "RobloxPlayerBeta.exe", "display_name": "Roblox"},
                ],
            },
            headers=headers_a,
        )
        assert create_games.status_code == 201, create_games.text
        games = create_games.json()
        assert games["daily_limit_min"] == 45
        assert [i["app_identifier"] for i in games["items"]] == [
            "robloxplayerbeta.exe",
            "steam.exe",
        ]

        # Duplicate group name -> 409
        dup_name = client.post(
            f"/children/{child_a_id}/app-groups",
            json={"name": "Games", "daily_limit_min": 30, "items": []},
            headers=headers_a,
        )
        assert dup_name.status_code == 409

        # Duplicate app_identifier across groups (case-insensitive) -> 409
        dup_app = client.post(
            f"/children/{child_a_id}/app-groups",
            json={
                "name": "Weekend Games",
                "daily_limit_min": 60,
                "items": [{"app_identifier": "steam.exe", "display_name": "Steam"}],
            },
            headers=headers_a,
        )
        assert dup_app.status_code == 409

        # Invalid daily_limit_min outside 5..720 -> 422
        bad_limit = client.post(
            f"/children/{child_a_id}/app-groups",
            json={"name": "Too Short", "daily_limit_min": 3, "items": []},
            headers=headers_a,
        )
        assert bad_limit.status_code == 422

        # Create unlimited Study group (daily_limit_min = None)
        create_study = client.post(
            f"/children/{child_a_id}/app-groups",
            json={
                "name": "Study",
                "daily_limit_min": None,
                "items": [{"app_identifier": "vscode.exe", "display_name": "VS Code"}],
            },
            headers=headers_a,
        )
        assert create_study.status_code == 201, create_study.text
        study = create_study.json()
        assert study["daily_limit_min"] is None

        # Create a Device + Policy + Events today & yesterday for usage calculation
        raw_token = "ag-agent-device-token-secret"
        device = Device(
            id="ag-dev-1",
            child_id=child_a_id,
            name="Kid Laptop",
            device_token_hash=_hash_token(raw_token),
            is_active=True,
        )
        policy = Policy(
            id="ag-pol-1",
            child_id=child_a_id,
            name="Active Pol",
            version=1,
            is_active=True,
            weekday_limit_min=120,
            weekend_limit_min=180,
        )
        db_session.add_all([device, policy])
        db_session.flush()

        now = datetime.now(timezone.utc)
        today_noon = datetime(now.year, now.month, now.day, 0, 1, 0, tzinfo=timezone.utc)
        yesterday = today_noon - timedelta(days=1)

        db_session.add_all(
            [
                # Today: Steam 30 min (app_start) + Roblox 20 min (app_stop) = 50 min (> 45m limit!)
                Event(
                    ts=today_noon,
                    device_id=device.id,
                    child_id=child_a_id,
                    type="app_start",
                    subject="STEAM.EXE",
                    duration_sec=1800,
                    policy_id=policy.id,
                ),
                Event(
                    ts=today_noon + timedelta(seconds=30),
                    device_id=device.id,
                    child_id=child_a_id,
                    type="app_stop",
                    subject="robloxplayerbeta.exe",
                    duration_sec=1200,
                    policy_id=policy.id,
                ),
                # Today: Study (VS Code) 90 min -> unlimited (never exceeded)
                Event(
                    ts=today_noon + timedelta(seconds=60),
                    device_id=device.id,
                    child_id=child_a_id,
                    type="app_start",
                    subject="vscode.exe",
                    duration_sec=5400,
                    policy_id=policy.id,
                ),
                # Yesterday: Steam 60 min -> must NOT be counted in today's usage
                Event(
                    ts=yesterday,
                    device_id=device.id,
                    child_id=child_a_id,
                    type="app_start",
                    subject="steam.exe",
                    duration_sec=3600,
                    policy_id=policy.id,
                ),
            ]
        )
        db_session.commit()

        # Verify independent daily usage calculation
        usage_resp = client.get(f"/children/{child_a_id}/app-groups/usage")
        assert usage_resp.status_code == 200, usage_resp.text
        usage_by_name = {g["name"]: g for g in usage_resp.json()["groups"]}

        assert usage_by_name["Games"]["daily_limit_min"] == 45
        assert usage_by_name["Games"]["used_min"] == 50.0
        assert usage_by_name["Games"]["remaining_min"] == 0.0
        assert usage_by_name["Games"]["exceeded"] is True

        assert usage_by_name["Study"]["daily_limit_min"] is None
        assert usage_by_name["Study"]["used_min"] == 90.0
        assert usage_by_name["Study"]["remaining_min"] is None
        assert usage_by_name["Study"]["exceeded"] is False

        # Agent endpoint GET /api/agent/app-groups returns active groups for device's child
        assert client.get("/api/agent/app-groups").status_code == 401
        agent_resp = client.get(
            "/api/agent/app-groups",
            headers={"Authorization": f"Bearer {raw_token}"},
        )
        assert agent_resp.status_code == 200, agent_resp.text
        agent_data = agent_resp.json()
        assert agent_data["child_id"] == child_a_id
        assert {g["name"] for g in agent_data["groups"]} == {"Games", "Study"}

        # PATCH: update Games to unlimited (daily_limit_min = None), attempt conflicting item -> 409
        conflict_patch = client.patch(
            f"/children/{child_a_id}/app-groups/{games['id']}",
            json={"items": [{"app_identifier": "vscode.exe"}]},
            headers=headers_a,
        )
        assert conflict_patch.status_code == 409

        unlimited_patch = client.patch(
            f"/children/{child_a_id}/app-groups/{games['id']}",
            json={"daily_limit_min": None},
            headers=headers_a,
        )
        assert unlimited_patch.status_code == 200
        assert unlimited_patch.json()["daily_limit_min"] is None

        # Scoped child-view can read app-groups and usage, cannot mutate
        _provision_child_view(client, headers_a, child_a_id, "cv-ag@example.com")
        with TestClient(app) as cv_client:
            cv_login = _login(cv_client, "cv-ag@example.com", "ChildViewPass123!")
            assert cv_login.status_code == 200
            cv_headers = {
                "Origin": ALLOWED_ORIGIN,
                "X-CSRF-Token": cv_client.cookies.get("ogk_csrf", ""),
            }
            assert cv_client.get(f"/children/{child_a_id}/app-groups").status_code == 200
            assert cv_client.get(f"/children/{child_a_id}/app-groups/usage").status_code == 200
            assert (
                cv_client.post(
                    f"/children/{child_a_id}/app-groups",
                    json={"name": "Hack", "daily_limit_min": 60, "items": []},
                    headers=cv_headers,
                ).status_code
                == 403
            )

        # Soft-archive Games (?archive=true) releases steam.exe so a new group can claim it!
        arch_resp = client.delete(
            f"/children/{child_a_id}/app-groups/{games['id']}?archive=true",
            headers=headers_a,
        )
        assert arch_resp.status_code == 200
        assert arch_resp.json() == {"id": games["id"], "archived": True, "deleted": False}

        # Default list hides archived; include_archived=true shows it
        active_list = client.get(f"/children/{child_a_id}/app-groups").json()["groups"]
        assert [g["name"] for g in active_list] == ["Study"]
        all_list = client.get(
            f"/children/{child_a_id}/app-groups?include_archived=true"
        ).json()["groups"]
        assert {g["name"] for g in all_list} == {"Study", "Games"}

        # Re-assigning steam.exe to a new active group succeeds after archive released items
        reclaim = client.post(
            f"/children/{child_a_id}/app-groups",
            json={
                "name": "Games Reborn",
                "daily_limit_min": 60,
                "items": [{"app_identifier": "steam.exe"}],
            },
            headers=headers_a,
        )
        assert reclaim.status_code == 201, reclaim.text
        reborn_id = reclaim.json()["id"]

        # Hard delete removes group completely
        del_resp = client.delete(
            f"/children/{child_a_id}/app-groups/{reborn_id}",
            headers=headers_a,
        )
        assert del_resp.status_code == 200
        assert del_resp.json() == {"id": reborn_id, "archived": False, "deleted": True}

        # Cross-parent IDOR -> 404 on every endpoint
        with TestClient(app) as client_b:
            headers_b = _register_parent(client_b, "ag-parent-b@example.com")
            assert client_b.get(f"/children/{child_a_id}/app-groups").status_code == 404
            assert client_b.get(f"/children/{child_a_id}/app-groups/usage").status_code == 404
            assert (
                client_b.post(
                    f"/children/{child_a_id}/app-groups",
                    json={"name": "Hijack", "daily_limit_min": 30, "items": []},
                    headers=headers_b,
                ).status_code
                == 404
            )
            assert (
                client_b.patch(
                    f"/children/{child_a_id}/app-groups/{study['id']}",
                    json={"name": "Hijack"},
                    headers=headers_b,
                ).status_code
                == 404
            )
            assert (
                client_b.delete(
                    f"/children/{child_a_id}/app-groups/{study['id']}",
                    headers=headers_b,
                ).status_code
                == 404
            )

        # Audit logs recorded for app group lifecycle
        actions = {
            row.action
            for row in db_session.execute(
                select(AuditLog).where(AuditLog.child_id == child_a_id)
            ).scalars().all()
        }
        assert {
            "app_group_created",
            "app_group_updated",
            "app_group_archived",
            "app_group_deleted",
        }.issubset(actions)


# ---------------------------------------------------------------------------
# 3. F1 — Reward Tasks API (Idempotent Approval, Daily 180m Cap, Child-View Submit)
# ---------------------------------------------------------------------------


class TestRewardTasks:
    def test_full_reward_task_lifecycle_idempotency_cap_reject_and_idor(self, client, db_session):
        headers_a = _register_parent(client, "rt-parent-a@example.com")
        child_a = _create_child(client, headers_a, name="An", age=11)
        child_a_id = child_a["id"]

        # Create device + active policy so approval also creates override_granted Event
        device = Device(
            id="rt-dev-1",
            child_id=child_a_id,
            name="An Laptop",
            device_token_hash=_hash_token("rt-dev-tok"),
            is_active=True,
        )
        policy = Policy(
            id="rt-pol-1",
            child_id=child_a_id,
            name="An Active Policy",
            version=1,
            is_active=True,
            weekday_limit_min=90,
            weekend_limit_min=150,
        )
        db_session.add_all([device, policy])
        db_session.commit()

        # Parent creates Task 1 (60m)
        t1_resp = client.post(
            f"/children/{child_a_id}/reward-tasks",
            json={
                "title": "Finish Math Homework",
                "description": "Complete pages 12-14",
                "reward_minutes": 60,
            },
            headers=headers_a,
        )
        assert t1_resp.status_code == 201, t1_resp.text
        t1 = t1_resp.json()
        assert t1["status"] == "assigned"
        assert t1["reward_minutes"] == 60

        # Parent cannot approve an unassigned/unsubmitted task -> 409
        premature = client.post(
            f"/children/{child_a_id}/reward-tasks/{t1['id']}/review",
            json={"decision": "approve"},
            headers=headers_a,
        )
        assert premature.status_code == 409

        # Provision child-view for Child A
        _provision_child_view(client, headers_a, child_a_id, "cv-rt@example.com")
        with TestClient(app) as cv_client:
            assert _login(cv_client, "cv-rt@example.com", "ChildViewPass123!").status_code == 200
            cv_headers = {
                "Origin": ALLOWED_ORIGIN,
                "X-CSRF-Token": cv_client.cookies.get("ogk_csrf", ""),
            }

            # child-view can list tasks
            cv_list = cv_client.get(f"/children/{child_a_id}/reward-tasks")
            assert cv_list.status_code == 200
            assert len(cv_list.json()["tasks"]) == 1

            # child-view cannot create or review tasks (403)
            assert (
                cv_client.post(
                    f"/children/{child_a_id}/reward-tasks",
                    json={"title": "Self reward", "reward_minutes": 120},
                    headers=cv_headers,
                ).status_code
                == 403
            )

            # child-view submits task, attempting to tamper with reward_minutes=999 & status='approved'
            sub_resp = cv_client.post(
                f"/children/{child_a_id}/reward-tasks/{t1['id']}/submit",
                json={
                    "child_note": "Done with all exercises!",
                    "reward_minutes": 999,
                    "status": "approved",
                },
                headers=cv_headers,
            )
            assert sub_resp.status_code == 200, sub_resp.text
            sub_data = sub_resp.json()
            assert sub_data["status"] == "submitted"
            assert sub_data["reward_minutes"] == 60  # Tampered reward_minutes ignored!
            assert sub_data["child_note"] == "Done with all exercises!"
            assert sub_data["submitted_at"] is not None

            # Re-submitting already submitted task -> 409
            resub = cv_client.post(
                f"/children/{child_a_id}/reward-tasks/{t1['id']}/submit",
                json={"child_note": "Again"},
                headers=cv_headers,
            )
            assert resub.status_code == 409

            # child-view cannot review its own submitted task (403)
            assert (
                cv_client.post(
                    f"/children/{child_a_id}/reward-tasks/{t1['id']}/review",
                    json={"decision": "approve"},
                    headers=cv_headers,
                ).status_code
                == 403
            )

        # Parent approves Task 1 -> credits bonus_today_min once (60m) + override_granted event + audit log
        app1 = client.post(
            f"/children/{child_a_id}/reward-tasks/{t1['id']}/review",
            json={"decision": "approve", "parent_note": "Great work!"},
            headers=headers_a,
        )
        assert app1.status_code == 200, app1.text
        app1_data = app1.json()
        assert app1_data["status"] == "approved"
        assert app1_data["credited_at"] is not None
        assert app1_data["resolved_at"] is not None

        db_session.expire_all()
        child_row = db_session.get(Child, child_a_id)
        assert child_row.bonus_today_min == 60
        assert child_row.bonus_date == datetime.now(timezone.utc).date()

        override_events = db_session.execute(
            select(Event).where(
                Event.child_id == child_a_id,
                Event.type == "override_granted",
            )
        ).scalars().all()
        assert len(override_events) == 1
        assert override_events[0].duration_sec == 60 * 60

        # Double-approve MUST return 409 Conflict and NEVER double-credit!
        double_app = client.post(
            f"/children/{child_a_id}/reward-tasks/{t1['id']}/review",
            json={"decision": "approve"},
            headers=headers_a,
        )
        assert double_app.status_code == 409
        db_session.expire_all()
        assert db_session.get(Child, child_a_id).bonus_today_min == 60

        # Daily 180-minute cap test:
        # Approve Task 2 (120m) -> total 60 + 120 = 180m (allowed, exact boundary!)
        t2 = client.post(
            f"/children/{child_a_id}/reward-tasks",
            json={"title": "Clean Bedroom", "reward_minutes": 120},
            headers=headers_a,
        ).json()
        assert (
            client.post(
                f"/children/{child_a_id}/reward-tasks/{t2['id']}/submit",
                json={"child_note": "Sparkling clean"},
                headers=headers_a,
            ).status_code
            == 200
        )
        assert (
            client.post(
                f"/children/{child_a_id}/reward-tasks/{t2['id']}/review",
                json={"decision": "approve"},
                headers=headers_a,
            ).status_code
            == 200
        )
        db_session.expire_all()
        assert db_session.get(Child, child_a_id).bonus_today_min == 180

        # Task 3 (10m) would push to 190m > 180m cap -> 422!
        t3 = client.post(
            f"/children/{child_a_id}/reward-tasks",
            json={"title": "Read a Chapter", "reward_minutes": 10},
            headers=headers_a,
        ).json()
        assert (
            client.post(
                f"/children/{child_a_id}/reward-tasks/{t3['id']}/submit",
                json={},
                headers=headers_a,
            ).status_code
            == 200
        )
        cap_resp = client.post(
            f"/children/{child_a_id}/reward-tasks/{t3['id']}/review",
            json={"decision": "approve"},
            headers=headers_a,
        )
        assert cap_resp.status_code == 422
        db_session.expire_all()
        assert db_session.get(Child, child_a_id).bonus_today_min == 180
        assert db_session.get(RewardTask, t3["id"]).status == "submitted"

        # Reject Task 3 -> transitions to rejected without crediting; subsequent approve -> 409
        rej_resp = client.post(
            f"/children/{child_a_id}/reward-tasks/{t3['id']}/review",
            json={"decision": "reject", "parent_note": "Please finish the whole chapter"},
            headers=headers_a,
        )
        assert rej_resp.status_code == 200
        assert rej_resp.json()["status"] == "rejected"
        assert rej_resp.json()["credited_at"] is None
        assert (
            client.post(
                f"/children/{child_a_id}/reward-tasks/{t3['id']}/review",
                json={"decision": "approve"},
                headers=headers_a,
            ).status_code
            == 409
        )

        # Deterministic newest-first ordering check using explicit created_at values
        base_ts = datetime(2026, 12, 27, 10, 0, 0, tzinfo=timezone.utc)
        for idx, tid in enumerate([t1["id"], t2["id"], t3["id"]]):
            row = db_session.get(RewardTask, tid)
            row.created_at = base_ts + timedelta(minutes=idx * 10)
        db_session.commit()

        ordered = client.get(f"/children/{child_a_id}/reward-tasks").json()["tasks"]
        assert [t["id"] for t in ordered] == [t3["id"], t2["id"], t1["id"]]

        # Cross-parent IDOR -> 404 across all reward task endpoints
        with TestClient(app) as client_b:
            headers_b = _register_parent(client_b, "rt-parent-b@example.com")
            assert client_b.get(f"/children/{child_a_id}/reward-tasks").status_code == 404
            assert (
                client_b.post(
                    f"/children/{child_a_id}/reward-tasks",
                    json={"title": "Foreign", "reward_minutes": 15},
                    headers=headers_b,
                ).status_code
                == 404
            )
            assert (
                client_b.post(
                    f"/children/{child_a_id}/reward-tasks/{t1['id']}/submit",
                    json={},
                    headers=headers_b,
                ).status_code
                == 404
            )
            assert (
                client_b.post(
                    f"/children/{child_a_id}/reward-tasks/{t1['id']}/review",
                    json={"decision": "approve"},
                    headers=headers_b,
                ).status_code
                == 404
            )

        # Verify audit log recorded reward_task_approved
        approved_logs = db_session.execute(
            select(AuditLog).where(
                AuditLog.child_id == child_a_id,
                AuditLog.action == "reward_task_approved",
            )
        ).scalars().all()
        assert len(approved_logs) == 2

    def test_bonus_day_rollover_resets_daily_cap_for_new_utc_day(self, client, db_session):
        headers = _register_parent(client, "rt-rollover@example.com")
        child = _create_child(client, headers, name="Rollover Kid", age=10)
        child_id = child["id"]

        # Simulate 180m credited YESTERDAY
        yesterday = datetime.now(timezone.utc).date() - timedelta(days=1)
        child_row = db_session.get(Child, child_id)
        child_row.bonus_today_min = 180
        child_row.bonus_date = yesterday
        db_session.commit()

        task = client.post(
            f"/children/{child_id}/reward-tasks",
            json={"title": "Morning Reading", "reward_minutes": 30},
            headers=headers,
        ).json()
        assert (
            client.post(
                f"/children/{child_id}/reward-tasks/{task['id']}/submit",
                json={},
                headers=headers,
            ).status_code
            == 200
        )
        approve = client.post(
            f"/children/{child_id}/reward-tasks/{task['id']}/review",
            json={"decision": "approve"},
            headers=headers,
        )
        assert approve.status_code == 200, approve.text

        db_session.expire_all()
        refreshed = db_session.get(Child, child_id)
        assert refreshed.bonus_today_min == 30
        assert refreshed.bonus_date == datetime.now(timezone.utc).date()


# ---------------------------------------------------------------------------
# 4. F5 — Real RFC 6238 TOTP 2FA Lifecycle & Anti-Replay
# ---------------------------------------------------------------------------


class TestTotp2FA:
    def test_totp_unit_rfc6238_window_and_anti_replay(self):
        # RFC 6238 Appendix B test secret ("12345678901234567890" -> Base32 GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ)
        rfc_secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
        # At T = 59s (step 1), RFC 6238 SHA-1 8-digit is 94287082 -> 6-digit is 287082
        assert generate_totp_code(rfc_secret, for_time=59) == "287082"

        secret = generate_totp_secret()
        uri = build_otpauth_uri(secret, "parent@example.com")
        assert uri.startswith("otpauth://totp/")
        assert f"secret={secret}" in uri

        base_time = 1_700_000_010.0  # step = 56666667
        step_now = int(base_time // 30)
        code_now = generate_totp_code(secret, step=step_now)
        code_prev = generate_totp_code(secret, step=step_now - 1)
        code_next = generate_totp_code(secret, step=step_now + 1)
        code_too_old = generate_totp_code(secret, step=step_now - 2)

        assert verify_totp_code(secret, code_now, for_time=base_time) == step_now
        assert verify_totp_code(secret, code_prev, for_time=base_time) == step_now - 1
        assert verify_totp_code(secret, code_next, for_time=base_time) == step_now + 1
        assert verify_totp_code(secret, code_too_old, for_time=base_time) is None

        # Anti-replay: rejecting step <= last_used_step
        assert verify_totp_code(secret, code_now, last_used_step=step_now, for_time=base_time) is None
        assert verify_totp_code(secret, code_prev, last_used_step=step_now, for_time=base_time) is None
        assert verify_totp_code(secret, code_next, last_used_step=step_now, for_time=base_time) == step_now + 1

    def test_totp_full_lifecycle_anti_replay_recovery_and_disable(
        self, client, db_session, monkeypatch
    ):
        # Deterministic simulated clock so tests never flake across 30s boundaries
        clock = {"now": 1_700_000_010.0}
        monkeypatch.setattr("backend.app.services.totp.time.time", lambda: clock["now"])

        email = "totp-parent@example.com"
        password = "StrongTotpPassword123!"
        headers = _register_parent(client, email, password=password)

        # Initially disabled
        st0 = client.get("/auth/2fa/status")
        assert st0.status_code == 200
        assert st0.json() == {"enabled": False, "recovery_codes_remaining": 0}

        # 1. Enroll -> encrypted secret stored, totp_enabled still False
        enroll = client.post("/auth/2fa/enroll", headers=headers)
        assert enroll.status_code == 200, enroll.text
        secret = enroll.json()["secret"]
        otpauth_uri = enroll.json()["otpauth_uri"]
        assert secret and f"secret={secret}" in otpauth_uri

        parent = db_session.execute(select(Parent).where(Parent.email == email)).scalar_one()
        assert parent.totp_enabled is False
        assert parent.totp_secret_encrypted is not None
        assert parent.totp_secret_encrypted != secret  # Encrypted at rest!
        assert decrypt_sensitive(parent.totp_secret_encrypted) == secret

        # While still unverified, fresh login without code succeeds
        with TestClient(app) as unverified_login_client:
            assert _login(unverified_login_client, email, password).status_code == 200

        # 2. Verify with wrong code -> 401
        bad_verify = client.post(
            "/auth/2fa/verify",
            json={"code": "000000"},
            headers=headers,
        )
        assert bad_verify.status_code == 401

        # Verify with valid code -> enabled=True + 8 single-use recovery codes (hashed in DB!)
        code_verify = generate_totp_code(secret, for_time=clock["now"])
        verify_resp = client.post(
            "/auth/2fa/verify",
            json={"code": code_verify},
            headers=headers,
        )
        assert verify_resp.status_code == 200, verify_resp.text
        verify_data = verify_resp.json()
        assert verify_data["enabled"] is True
        recovery_codes = verify_data["recovery_codes"]
        assert len(recovery_codes) == 8
        assert len(set(recovery_codes)) == 8

        db_session.refresh(parent)
        assert parent.totp_enabled is True
        assert parent.totp_last_used_step == int(clock["now"] // 30)
        stored_hashes = json.loads(parent.totp_recovery_codes_hash_json)
        assert len(stored_hashes) == 8
        # NEVER store plaintext recovery codes in DB!
        for rc in recovery_codes:
            assert rc not in parent.totp_recovery_codes_hash_json
            assert rc.replace("-", "") not in parent.totp_recovery_codes_hash_json

        assert client.get("/auth/2fa/status").json() == {
            "enabled": True,
            "recovery_codes_remaining": 8,
        }

        # 3. Login without code -> 401 ("TOTP code required") & counts toward lockout
        with TestClient(app) as login_client:
            no_code = _login(login_client, email, password)
            assert no_code.status_code == 401
            assert "totp" in no_code.json()["detail"].lower()
            db_session.refresh(parent)
            assert parent.failed_login_attempts == 1

            # 4. Login with wrong code -> 401
            wrong_code = _login(login_client, email, password, totp_code="999999")
            assert wrong_code.status_code == 401
            db_session.refresh(parent)
            assert parent.failed_login_attempts == 2

            # 5. Advance 1 step (30s) and login with valid TOTP code -> 200
            clock["now"] += 30.0
            valid_login_code = generate_totp_code(secret, for_time=clock["now"])
            ok_login = _login(login_client, email, password, totp_code=valid_login_code)
            assert ok_login.status_code == 200, ok_login.text
            assert ok_login.json()["user"]["totp_enabled"] is True
            db_session.refresh(parent)
            assert parent.failed_login_attempts == 0

        # 6. Replay the EXACT same TOTP code -> 401!
        with TestClient(app) as replay_client:
            replay = _login(replay_client, email, password, totp_code=valid_login_code)
            assert replay.status_code == 401

        # 7. Login with single-use recovery code -> 200 (consumed!)
        used_recovery = recovery_codes[0]
        with TestClient(app) as rec_client:
            rec_ok = _login(rec_client, email, password, totp_code=used_recovery)
            assert rec_ok.status_code == 200, rec_ok.text

        assert client.get("/auth/2fa/status").json() == {
            "enabled": True,
            "recovery_codes_remaining": 7,
        }

        # 8. Reuse same recovery code -> 401!
        with TestClient(app) as rec_replay_client:
            rec_replay = _login(rec_replay_client, email, password, totp_code=used_recovery)
            assert rec_replay.status_code == 401

        # 9. Disable requires BOTH valid password AND valid TOTP/recovery code
        clock["now"] += 30.0
        disable_code = generate_totp_code(secret, for_time=clock["now"])
        assert (
            client.post(
                "/auth/2fa/disable",
                json={"password": "WrongPassword!", "code": disable_code},
                headers=headers,
            ).status_code
            == 401
        )
        assert (
            client.post(
                "/auth/2fa/disable",
                json={"password": password, "code": "000000"},
                headers=headers,
            ).status_code
            == 401
        )
        dis_ok = client.post(
            "/auth/2fa/disable",
            json={"password": password, "code": disable_code},
            headers=headers,
        )
        assert dis_ok.status_code == 200
        assert dis_ok.json() == {"enabled": False}

        db_session.refresh(parent)
        assert parent.totp_enabled is False
        assert parent.totp_secret_encrypted is None
        assert parent.totp_recovery_codes_hash_json is None
        assert parent.totp_last_used_step is None

        # 10. Login without code now succeeds -> 200
        with TestClient(app) as post_disable_client:
            assert _login(post_disable_client, email, password).status_code == 200

        # Audit logs contain totp_enabled, totp_recovery_used, totp_disabled without leaking secrets
        logs = db_session.execute(
            select(AuditLog).where(AuditLog.parent_id == parent.id)
        ).scalars().all()
        actions = {log.action for log in logs}
        assert {"totp_enabled", "totp_recovery_used", "totp_disabled"}.issubset(actions)
        for log in logs:
            assert secret not in (log.new_value or "")
            assert used_recovery not in (log.new_value or "")
