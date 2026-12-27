"""Regression tests for confirmed P0 and P1 backend fixes.

Covers:
1. P0: Automatic OGK_AES_GCM_KEY provisioning in seed_demo (valid 32-byte key,
   non-overwriting idempotency, never printed to stdout).
2. P0: backend/requirements.txt clean UTF-8 encoding without BOM.
3. P1: WS /ws/agent access_token_expires_at enforcement (close code 4001),
   reconnect non-eviction race fix, and short-lived DB sessions.
4. P1: child-view role allowed to POST /auth/logout with valid CSRF + Origin,
   still blocked without CSRF / bad Origin, and still blocked on data mutations.
5. P1: seed_demo.check_alembic_stamp_needed returns the exact pre-F5 revision
   for unstamped legacy DBs instead of prematurely returning "head".
"""

from __future__ import annotations

import base64
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from starlette.websockets import WebSocketDisconnect

from backend.app.api.ws_agent import WS_CLOSE_TOKEN_EXPIRED, agent_websocket, manager
from backend.app.core.config import BACKEND_DIR
from backend.app.core.crypto import decrypt_sensitive, encrypt_sensitive
from backend.app.core.database import get_db
from backend.app.models import Child, Device, Parent
from backend.app.services.auth import _hash_token, hash_password
from backend.scripts.seed_demo import (
    check_alembic_stamp_needed,
    ensure_demo_aes_gcm_key,
    main as seed_demo_main,
    parse_env_file,
    verify_aes_gcm_key_b64,
)

ALLOWED_ORIGIN = "http://localhost:5173"


class TestRequirementsEncoding:
    """Verify backend/requirements.txt is clean UTF-8 without BOM."""

    def test_requirements_txt_is_utf8_without_bom(self):
        req_path = BACKEND_DIR / "requirements.txt"
        raw = req_path.read_bytes()
        assert not raw.startswith(b"\xff\xfe"), "requirements.txt must not have UTF-16 LE BOM"
        assert not raw.startswith(b"\xfe\xff"), "requirements.txt must not have UTF-16 BE BOM"
        assert not raw.startswith(b"\xef\xbb\xbf"), "requirements.txt must not have UTF-8 BOM"
        decoded = raw.decode("utf-8")
        assert "fastapi==" in decoded
        assert "alembic==" in decoded
        assert "cryptography==" in decoded


class TestWebSocketHardening:
    """Tests for WS /ws/agent token expiry, reconnect non-eviction, and short-lived DB sessions."""

    def test_ws_rejects_expired_access_token_with_4001(self, client: TestClient, db_session, test_child):
        expired_token = "ws-expired-token-12345"
        device = Device(
            id="ws-expired-device-1",
            child_id=test_child.id,
            name="Expired WS Device",
            device_token_hash=_hash_token(expired_token),
            is_active=True,
            access_token_expires_at=datetime.now(timezone.utc) - timedelta(minutes=5),
        )
        db_session.add(device)
        db_session.commit()

        with pytest.raises(WebSocketDisconnect) as exc_info:
            with client.websocket_connect(
                "/ws/agent",
                headers={"Authorization": f"Bearer {expired_token}"},
            ) as ws:
                ws.receive_text()

        assert exc_info.value.code == WS_CLOSE_TOKEN_EXPIRED == 4001
        assert not manager.is_connected(device.id)

    def test_ws_accepts_non_expired_access_token(self, client: TestClient, db_session, test_child):
        valid_token = "ws-valid-token-12345"
        device = Device(
            id="ws-valid-device-1",
            child_id=test_child.id,
            name="Valid WS Device",
            device_token_hash=_hash_token(valid_token),
            is_active=True,
            access_token_expires_at=datetime.now(timezone.utc) + timedelta(minutes=30),
        )
        db_session.add(device)
        db_session.commit()

        with client.websocket_connect(
            "/ws/agent",
            headers={"Authorization": f"Bearer {valid_token}"},
        ) as ws:
            assert manager.is_connected(device.id)
            ws.send_text(json.dumps({"type": "ping"}))

        assert not manager.is_connected(device.id)

    def test_ws_reconnect_does_not_evict_new_socket_when_old_closes(
        self, client: TestClient, db_session
    ):
        # Register & login a parent so we can push an urgent command to the reconnected socket
        reg = client.post(
            "/auth/register",
            json={
                "full_name": "WS Reconnect Parent",
                "email": "ws-reconnect@example.com",
                "password": "StrongPassword123!",
                "confirm_password": "StrongPassword123!",
                "consent_accepted": True,
            },
            headers={"Origin": ALLOWED_ORIGIN},
        )
        assert reg.status_code == 201
        parent_id = reg.json()["user"]["id"]
        headers = {
            "Origin": ALLOWED_ORIGIN,
            "X-CSRF-Token": client.cookies.get("ogk_csrf", ""),
        }

        child = Child(
            id="ws-reconnect-child",
            parent_id=parent_id,
            name="Reconnect Child",
            age=10,
        )
        db_session.add(child)
        db_session.flush()

        token = "ws-reconnect-device-token"
        device = Device(
            id="ws-reconnect-device",
            child_id=child.id,
            name="Reconnect Device",
            device_token_hash=_hash_token(token),
            is_active=True,
            access_token_expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        db_session.add(device)
        db_session.commit()

        ws_headers = {"Authorization": f"Bearer {token}"}

        # Open old socket, then reconnect with new socket, then close old socket
        with client.websocket_connect("/ws/agent", headers=ws_headers) as old_ws:
            assert manager.is_connected(device.id)
            with client.websocket_connect("/ws/agent", headers=ws_headers) as new_ws:
                assert manager.is_connected(device.id)
                # Close old_ws explicitly while new_ws remains open
                old_ws.close()
                # Force old_ws context exit cleanly by sending a ping on new_ws and issuing command
                assert manager.is_connected(device.id)

                resp = client.post(
                    f"/devices/{device.id}/commands",
                    json={"child_id": child.id, "command": "lock", "message": "Reconnect test"},
                    headers=headers,
                )
                assert resp.status_code == 200
                pushed = json.loads(new_ws.receive_text())
                assert pushed["type"] == "urgent_command"
                assert pushed["command_type"] == "lock"

        assert not manager.is_connected(device.id)

    def test_connection_manager_disconnect_checks_socket_identity(self):
        fake_old = object()
        fake_new = object()
        manager._connections["dev-race-test"] = fake_new
        try:
            manager.disconnect("dev-race-test", fake_old)
            assert manager._connections.get("dev-race-test") is fake_new
            manager.disconnect("dev-race-test", fake_new)
            assert "dev-race-test" not in manager._connections
        finally:
            manager._connections.pop("dev-race-test", None)

    def test_ws_handler_does_not_hold_depends_get_db(self):
        import inspect

        sig = inspect.signature(agent_websocket)
        for param in sig.parameters.values():
            default = param.default
            assert getattr(default, "dependency", None) is not get_db


class TestChildViewLogout:
    """Verify child-view role can log out with valid CSRF+Origin, still blocked otherwise."""

    def _create_child_view_session(self, client: TestClient, db_session, email: str):
        parent = Parent(
            id=f"parent-owner-{email}",
            email=f"owner-{email}",
            password_hash=hash_password("OwnerPass123!"),
            full_name="Owner Parent",
            role="parent",
            is_active=True,
            consent_accepted_at=datetime.now(timezone.utc),
        )
        db_session.add(parent)
        db_session.flush()

        child = Child(
            id=f"child-scope-{email}",
            parent_id=parent.id,
            name="Scoped Child",
            age=9,
        )
        db_session.add(child)
        db_session.flush()

        child_view = Parent(
            id=f"child-view-{email}",
            email=email,
            password_hash=hash_password("ChildViewPass123!"),
            full_name="Child View Account",
            role="child-view",
            child_view_child_id=child.id,
            is_active=True,
            consent_accepted_at=datetime.now(timezone.utc),
        )
        db_session.add(child_view)
        db_session.commit()

        login_resp = client.post(
            "/auth/login",
            json={"email": email, "password": "ChildViewPass123!"},
            headers={"Origin": ALLOWED_ORIGIN},
        )
        assert login_resp.status_code == 200, login_resp.text
        return client.cookies.get("ogk_csrf", "")

    def test_child_view_logout_succeeds_with_valid_csrf_and_origin(
        self, client: TestClient, db_session
    ):
        csrf = self._create_child_view_session(client, db_session, "cv-ok@example.com")
        assert csrf

        # Sanity: child-view is authenticated
        assert client.get("/auth/me").status_code == 200

        # Data mutation is STILL blocked with 403 even with valid CSRF
        mutate = client.post(
            "/children",
            json={"name": "Unauthorized Child", "age": 8},
            headers={"Origin": ALLOWED_ORIGIN, "X-CSRF-Token": csrf},
        )
        assert mutate.status_code == 403

        # Logout succeeds with valid CSRF + Origin
        logout_resp = client.post(
            "/auth/logout",
            headers={"Origin": ALLOWED_ORIGIN, "X-CSRF-Token": csrf},
        )
        assert logout_resp.status_code == 200
        assert logout_resp.json() == {"ok": True}

        # Session is revoked after logout
        assert client.get("/auth/me").status_code == 401

    def test_child_view_logout_rejected_without_csrf_or_with_bad_origin(
        self, client: TestClient, db_session
    ):
        csrf = self._create_child_view_session(client, db_session, "cv-csrf@example.com")

        # Missing CSRF -> 403
        no_csrf = client.post(
            "/auth/logout",
            headers={"Origin": ALLOWED_ORIGIN},
        )
        assert no_csrf.status_code == 403

        # Wrong CSRF -> 403
        bad_csrf = client.post(
            "/auth/logout",
            headers={"Origin": ALLOWED_ORIGIN, "X-CSRF-Token": "wrong-csrf"},
        )
        assert bad_csrf.status_code == 403

        # Disallowed Origin -> 403
        bad_origin = client.post(
            "/auth/logout",
            headers={"Origin": "https://evil.example", "X-CSRF-Token": csrf},
        )
        assert bad_origin.status_code == 403

        # Session must still be active after rejected attempts
        assert client.get("/auth/me").status_code == 200


class TestSeedDemoAesGcmAndAlembicStamp:
    """Tests for OGK_AES_GCM_KEY provisioning and exact Alembic revision detection."""

    def test_ensure_demo_aes_gcm_key_provisions_valid_32_byte_key_without_overwriting(
        self, tmp_path: Path, monkeypatch, capsys
    ):
        monkeypatch.delenv("OGK_AES_GCM_KEY", raising=False)
        env_file = tmp_path / ".env"

        # 1. Generates a fresh valid 32-byte URL-safe base64 key
        info_1 = ensure_demo_aes_gcm_key(env_path=env_file, write_env=True)
        assert info_1["generated_new"] is True
        assert env_file.exists()

        env_values_1 = parse_env_file(env_file)
        key_1 = env_values_1["OGK_AES_GCM_KEY"]
        assert os.environ["OGK_AES_GCM_KEY"] == key_1
        assert verify_aes_gcm_key_b64(key_1)
        decoded_1 = base64.urlsafe_b64decode(key_1 + "=" * (-len(key_1) % 4))
        assert len(decoded_1) == 32

        # Verify actual AES-GCM encrypt/decrypt works with the provisioned key
        ct = encrypt_sensitive("Bé Minh")
        assert decrypt_sensitive(ct) == "Bé Minh"

        # 2. Clearing process env and running again loads from .env without overwriting
        monkeypatch.delenv("OGK_AES_GCM_KEY", raising=False)
        info_2 = ensure_demo_aes_gcm_key(env_path=env_file, write_env=True)
        assert info_2["generated_new"] is False
        assert os.environ["OGK_AES_GCM_KEY"] == key_1
        assert parse_env_file(env_file)["OGK_AES_GCM_KEY"] == key_1

        # 3. CLI --keys-only must NEVER print OGK_AES_GCM_KEY value to stdout
        monkeypatch.delenv("OGK_AES_GCM_KEY", raising=False)
        monkeypatch.delenv("POLICY_ED25519_PRIVATE_KEY_B64", raising=False)
        monkeypatch.delenv("POLICY_ED25519_PUBLIC_KEY_B64", raising=False)
        rc = seed_demo_main(["--keys-only", "--env-file", str(env_file)])
        assert rc == 0
        captured = capsys.readouterr()
        assert key_1 not in captured.out
        assert key_1 not in captured.err

    @pytest.mark.parametrize(
        "target_rev,expected_stamp",
        [
            ("e5f6a7b8c9d0", "e5f6a7b8c9d0"),
            ("f7g8h9i0j1k2", "f7g8h9i0j1k2"),
            ("g1h2i3j4k5l6", "g1h2i3j4k5l6"),
            ("h2i3j4k5l6m7", "h2i3j4k5l6m7"),
            ("head", "head"),
        ],
    )
    def test_check_alembic_stamp_needed_detects_exact_pre_f5_and_f5_revisions(
        self, tmp_path: Path, monkeypatch, target_rev: str, expected_stamp: str
    ):
        db_file = tmp_path / f"legacy_{target_rev}.db"
        db_url = f"sqlite:///{db_file.as_posix()}"
        monkeypatch.setenv("DATABASE_URL", db_url)

        alembic_cfg = AlembicConfig(str(BACKEND_DIR / "alembic.ini"))
        alembic_cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
        alembic_cfg.set_main_option("sqlalchemy.url", db_url)

        # Build an authentic schema at `target_rev`, then drop alembic_version to simulate
        # an unstamped legacy database created with create_all() at that point in history.
        alembic_command.upgrade(alembic_cfg, target_rev)

        eng = create_engine(db_url)
        try:
            with eng.begin() as conn:
                conn.execute(text("DROP TABLE alembic_version"))
        finally:
            eng.dispose()

        detected = check_alembic_stamp_needed(db_url)
        assert detected == expected_stamp

        # Verify stamping the detected revision and upgrading to head succeeds cleanly!
        alembic_command.stamp(alembic_cfg, detected)
        alembic_command.upgrade(alembic_cfg, "head")
