"""Tests for Command management API endpoints."""

import pytest
from fastapi.testclient import TestClient
from datetime import datetime, timezone

from backend.app.models import Parent, Child, Device, Command
from backend.app.services.auth import _hash_token

ALLOWED_ORIGIN = "http://localhost:5173"
REGISTER_EMAIL = "cmd-parent@example.com"
REGISTER_PASSWORD = "CmdPass123"


def _device_auth_headers(device_token: str) -> dict:
    return {"Authorization": f"Bearer {device_token}"}


def _register_and_login(client: TestClient) -> dict:
    client.post("/auth/register", json={
        "full_name": "Cmd Parent",
        "email": REGISTER_EMAIL,
        "password": REGISTER_PASSWORD,
        "confirm_password": REGISTER_PASSWORD,
        "consent_accepted": True,
    }, headers={"Origin": ALLOWED_ORIGIN})
    client.post("/auth/login", json={
        "email": REGISTER_EMAIL,
        "password": REGISTER_PASSWORD,
    }, headers={"Origin": ALLOWED_ORIGIN})
    csrf = client.cookies.get("ogk_csrf", "")
    return {"Origin": ALLOWED_ORIGIN, "X-CSRF-Token": csrf}


def _get_registered_parent(db_session) -> Parent:
    return db_session.query(Parent).filter(Parent.email == REGISTER_EMAIL).first()


def _make_device(db_session, child, token="cmd-device-token", is_active=True):
    device = Device(
        id="cmd-device-1", child_id=child.id, name="Cmd Device",
        device_token_hash=_hash_token(token), is_active=is_active,
    )
    db_session.add(device)
    db_session.commit()
    db_session.refresh(device)
    return device


class TestSendCommand:
    def test_command_creates_record(self, client, db_session):
        headers = _register_and_login(client)
        parent = _get_registered_parent(db_session)
        child = Child(id="cmd-child-1", parent_id=parent.id, name="Cmd Child", age=8)
        db_session.add(child)
        db_session.commit()
        db_session.refresh(child)
        device = _make_device(db_session, child)

        response = client.post(f"/devices/{device.id}/commands", json={
            "child_id": child.id,
            "command": "lock",
            "message": "Time limit reached",
        }, headers=headers)
        assert response.status_code == 200

        cmd = db_session.query(Command).filter(Command.device_id == device.id).first()
        assert cmd is not None
        assert cmd.command_type == "lock"
        assert cmd.status == "pending"
        assert cmd.parameters_json["message"] == "Time limit reached"


class TestAcknowledgeCommand:
    def test_ack_success(self, client, db_session):
        headers = _register_and_login(client)
        parent = _get_registered_parent(db_session)
        child = Child(id="cmd-child-2", parent_id=parent.id, name="Cmd Child 2", age=8)
        db_session.add(child)
        db_session.commit()
        db_session.refresh(child)
        device = _make_device(db_session, child, token="cmd-device-token")
        cmd = Command(
            id="cmd-ack-1", device_id=device.id, command_type="lock",
            status="pending", parameters_json={}, issued_by=parent.id,
            created_at=datetime.now(timezone.utc),
        )
        db_session.add(cmd)
        db_session.commit()

        response = client.post("/commands/cmd-ack-1/ack", headers=_device_auth_headers("cmd-device-token"))
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "acknowledged"
        assert data["acknowledged_at"] is not None

    def test_ack_not_pending(self, client, db_session):
        headers = _register_and_login(client)
        parent = _get_registered_parent(db_session)
        child = Child(id="cmd-child-3", parent_id=parent.id, name="Cmd Child 3", age=8)
        db_session.add(child)
        db_session.commit()
        db_session.refresh(child)
        device = _make_device(db_session, child, token="cmd-device-token")
        cmd = Command(
            id="cmd-ack-2", device_id=device.id, command_type="unlock",
            status="rejected", parameters_json={}, issued_by=parent.id,
            created_at=datetime.now(timezone.utc),
        )
        db_session.add(cmd)
        db_session.commit()

        response = client.post("/commands/cmd-ack-2/ack", headers=_device_auth_headers("cmd-device-token"))
        assert response.status_code == 422

    def test_ack_already_acknowledged_is_idempotent(self, client, db_session):
        headers = _register_and_login(client)
        parent = _get_registered_parent(db_session)
        child = Child(id="cmd-child-3b", parent_id=parent.id, name="Cmd Child 3b", age=8)
        db_session.add(child)
        db_session.commit()
        db_session.refresh(child)
        device = _make_device(db_session, child, token="cmd-device-token-3b")
        now = datetime.now(timezone.utc)
        cmd = Command(
            id="cmd-ack-2b", device_id=device.id, command_type="unlock",
            status="acknowledged", acknowledged_at=now, parameters_json={}, issued_by=parent.id,
            created_at=now,
        )
        db_session.add(cmd)
        db_session.commit()

        response = client.post("/commands/cmd-ack-2b/ack", headers=_device_auth_headers("cmd-device-token-3b"))
        assert response.status_code == 200
        assert response.json()["status"] == "acknowledged"

    def test_ack_wrong_device(self, client, db_session):
        headers = _register_and_login(client)
        parent = _get_registered_parent(db_session)
        child = Child(id="cmd-child-4", parent_id=parent.id, name="Cmd Child 4", age=8)
        db_session.add(child)
        db_session.commit()
        db_session.refresh(child)
        device = _make_device(db_session, child, token="cmd-device-token")
        other_device = Device(
            id="other-cmd-device", child_id=child.id, name="Other",
            device_token_hash=_hash_token("other-token"), is_active=True,
        )
        db_session.add(other_device)
        cmd = Command(
            id="cmd-ack-3", device_id=other_device.id, command_type="lock",
            status="pending", parameters_json={}, issued_by=parent.id,
            created_at=datetime.now(timezone.utc),
        )
        db_session.add(cmd)
        db_session.commit()

        response = client.post("/commands/cmd-ack-3/ack", headers=_device_auth_headers("cmd-device-token"))
        assert response.status_code == 404

    def test_ack_missing_auth(self, client, db_session):
        response = client.post("/commands/cmd-ack-1/ack")
        assert response.status_code == 401


class TestCommandList:
    def test_list_commands_ownership(self, client, db_session):
        headers = _register_and_login(client)
        parent = _get_registered_parent(db_session)
        child = Child(id="cmd-child-5", parent_id=parent.id, name="Cmd Child 5", age=8)
        db_session.add(child)
        db_session.commit()
        db_session.refresh(child)
        device = _make_device(db_session, child)
        for i in range(3):
            db_session.add(Command(
                id=f"cmd-list-{i}", device_id=device.id, command_type="lock",
                status="pending", parameters_json={}, issued_by=parent.id,
                created_at=datetime.now(timezone.utc),
            ))
        db_session.commit()

        response = client.get(f"/commands?device_id={device.id}", headers=headers)
        assert response.status_code == 200
        data = response.json()
        assert data["total"] == 3
        assert len(data["commands"]) == 3

    def test_list_commands_other_parent_404(self, client, db_session):
        headers = _register_and_login(client)
        parent = _get_registered_parent(db_session)
        child = Child(id="cmd-child-6", parent_id=parent.id, name="Cmd Child 6", age=8)
        db_session.add(child)
        db_session.commit()
        db_session.refresh(child)
        device = _make_device(db_session, child)

        # Log out parent1 so we can authenticate as a different parent
        client.post("/auth/logout", headers={"Origin": ALLOWED_ORIGIN, "X-CSRF-Token": client.cookies.get("ogk_csrf", "")})

        client.post("/auth/register", json={
            "full_name": "Other2", "email": "other2@example.com",
            "password": "OtherPass123", "confirm_password": "OtherPass123",
            "consent_accepted": True,
        }, headers={"Origin": ALLOWED_ORIGIN})
        csrf = client.cookies.get("ogk_csrf", "")
        other_headers = {"Origin": ALLOWED_ORIGIN, "X-CSRF-Token": csrf}

        response = client.get(f"/commands?device_id={device.id}", headers=other_headers)
        assert response.status_code == 404


class TestHeartbeatCommands:
    def test_heartbeat_returns_pending_commands(self, client, db_session):
        headers = _register_and_login(client)
        parent = _get_registered_parent(db_session)
        child = Child(id="cmd-child-7", parent_id=parent.id, name="Cmd Child 7", age=8)
        db_session.add(child)
        db_session.commit()
        db_session.refresh(child)
        device = _make_device(db_session, child, token="cmd-device-token")
        db_session.add(Command(
            id="cmd-hb-1", device_id=device.id, command_type="bonus_15m",
            status="pending", parameters_json={}, issued_by=parent.id,
            created_at=datetime.now(timezone.utc),
        ))
        db_session.commit()

        response = client.post("/heartbeat", json={"policy_version": 0},
                               headers=_device_auth_headers("cmd-device-token"))
        assert response.status_code == 200
        data = response.json()
        assert len(data["commands"]) == 1
        assert data["commands"][0]["command_type"] == "bonus_15m"
        assert data["commands"][0]["id"] == "cmd-hb-1"
