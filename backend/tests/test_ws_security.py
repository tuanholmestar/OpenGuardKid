"""Focused WebSocket security tests for /ws/agent (F5-E).

Covers the full token lifecycle through the real WebSocket endpoint:
missing token, invalid token, expired device token, revoked device, and a valid
active device authenticated via the supported Authorization header.
"""

import json
from datetime import datetime, timedelta, timezone

import pytest
from starlette.websockets import WebSocketDisconnect

from backend.app.api.ws_agent import WS_CLOSE_TOKEN_EXPIRED, manager
from backend.app.models import Device
from backend.app.services.auth import _hash_token

WS_AUTH_ERROR = 1008  # WebSocket close code for policy/auth violation


def _add_device(db_session, child, *, token, expires_at, is_active=True):
    device = Device(
        id=f"wssec-{token}",
        child_id=child.id,
        name="WS Security Device",
        device_token_hash=_hash_token(token),
        is_active=is_active,
        access_token_expires_at=expires_at,
    )
    db_session.add(device)
    db_session.commit()
    return device


def _connect_expect_close(client, token_header):
    headers = {"Authorization": f"Bearer {token_header}"} if token_header is not None else {}
    with pytest.raises(WebSocketDisconnect) as exc_info:
        with client.websocket_connect("/ws/agent", headers=headers) as ws:
            ws.receive_text()
    return exc_info.value.code


class TestWebSocketSecurity:
    def test_ws_missing_token_rejected(self, client, db_session, test_child):
        code = _connect_expect_close(client, None)
        assert code == WS_AUTH_ERROR

    def test_ws_invalid_token_rejected(self, client, db_session, test_child):
        code = _connect_expect_close(client, "not-a-real-device-token")
        assert code == WS_AUTH_ERROR

    def test_ws_expired_device_rejected(self, client, db_session, test_child):
        token = "wssec-expired-token"
        _add_device(
            db_session, test_child,
            token=token,
            expires_at=datetime.now(timezone.utc) - timedelta(minutes=1),
        )
        code = _connect_expect_close(client, token)
        assert code == WS_CLOSE_TOKEN_EXPIRED == 4001

    def test_ws_revoked_device_rejected(self, client, db_session, test_child):
        token = "wssec-revoked-token"
        _add_device(
            db_session, test_child,
            token=token,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=30),
            is_active=False,
        )
        code = _connect_expect_close(client, token)
        assert code == WS_AUTH_ERROR

    def test_ws_valid_active_device_accepted_via_authorization_header(
        self, client, db_session, test_child
    ):
        token = "wssec-valid-token"
        device = _add_device(
            db_session, test_child,
            token=token,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=30),
        )
        with client.websocket_connect(
            "/ws/agent", headers={"Authorization": f"Bearer {token}"}
        ) as ws:
            assert manager.is_connected(device.id)
            ws.send_text(json.dumps({"type": "ping"}))
        assert not manager.is_connected(device.id)