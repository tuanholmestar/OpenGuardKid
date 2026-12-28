"""WebSocket endpoint for urgent agent command delivery.

The Agent connects to ``WS /ws/agent`` with the device token in the
``Authorization: Bearer <token>`` header (NOT in the URL query string).
When a Parent issues an urgent command (``POST /devices/{id}/commands``), the
backend pushes the command to the Agent over the open WebSocket instead of
waiting for the next heartbeat poll. The Agent acknowledges receipt back over
the same WebSocket and the command record transitions to ``acknowledged``.

This provides sub-second urgent command delivery (target: ACK within 5s).
"""

import asyncio
from collections.abc import Iterator
from contextlib import contextmanager
import json
import logging
from datetime import datetime, timezone
from typing import Dict

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, status
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from backend.app.core.database import SessionLocal, get_db
from backend.app.models import Command, Device
from backend.app.services.auth import _hash_token

router = APIRouter(tags=["Agent WebSocket"])

logger = logging.getLogger(__name__)

WS_CLOSE_TOKEN_EXPIRED = 4001


@contextmanager
def _ws_db_session(websocket: WebSocket) -> Iterator[Session]:
    """Open a short-lived SQLAlchemy session for WebSocket DB operations.

    Honors FastAPI `get_db` dependency overrides in tests while opening an
    independent thread-safe Session against the override's Engine so the
    WebSocket handler never holds a long-lived session or collides with a
    caller's Session across threads.
    """
    override = websocket.app.dependency_overrides.get(get_db)
    if override is not None:
        gen = override()
        override_db: Session
        close_gen = False
        if isinstance(gen, Iterator):
            override_db = next(gen)
            close_gen = True
        else:
            override_db = gen
        try:
            bind = override_db.get_bind()
            if isinstance(bind, Engine):
                session = Session(bind=bind, autoflush=False, autocommit=False)
                try:
                    yield session
                except Exception:
                    session.rollback()
                    raise
                finally:
                    session.close()
            else:
                yield override_db
        finally:
            if close_gen:
                try:
                    next(gen)
                except StopIteration:
                    pass
        return

    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


class ConnectionManager:
    """Tracks live WebSocket connections keyed by device_id."""

    def __init__(self) -> None:
        self._connections: Dict[str, WebSocket] = {}
        self._lock = asyncio.Lock()

    async def connect(self, device_id: str, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._connections[device_id] = websocket

    def disconnect(self, device_id: str, websocket: WebSocket | None = None) -> None:
        if websocket is None or self._connections.get(device_id) is websocket:
            self._connections.pop(device_id, None)

    def is_connected(self, device_id: str) -> bool:
        return device_id in self._connections

    async def send_to_device(self, device_id: str, message: dict) -> bool:
        websocket = self._connections.get(device_id)
        if websocket is None:
            return False
        try:
            await websocket.send_text(json.dumps(message))
            return True
        except Exception:
            self.disconnect(device_id, websocket)
            return False


manager = ConnectionManager()


def _extract_token(websocket: WebSocket) -> str | None:
    """Extract device bearer token from Authorization header.

    Falls back to the ``token`` query parameter for backward compatibility,
    but the header is preferred (token must not appear in the URL).
    """
    auth = websocket.headers.get("authorization")
    if auth and auth.lower().startswith("bearer "):
        return auth.split(" ", 1)[1].strip()
    # Backward-compat fallback: query param (deprecated — token in URL is a leak risk)
    query_token = websocket.query_params.get("token")
    if query_token:
        logger.debug("WebSocket auth using deprecated query parameter fallback")
    return query_token


@router.websocket("/ws/agent")
async def agent_websocket(websocket: WebSocket) -> None:
    """WebSocket endpoint for the Windows Agent to receive urgent commands.

    Token is expected in the ``Authorization: Bearer <token>`` header.
    After authentication the connection stays open without holding a DB session.
    Short-lived DB sessions are opened only during initial auth and when
    processing each ``command_ack`` message.
    """
    token = _extract_token(websocket)
    if not token:
        logger.warning("WebSocket auth rejected: missing bearer token")
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    token_hash = _hash_token(token)
    device_id: str | None = None
    expired_device_id: str | None = None
    close_code: int | None = None

    with _ws_db_session(websocket) as db:
        device = (
            db.execute(select(Device).where(Device.device_token_hash == token_hash))
            .scalar_one_or_none()
        )
        if device is None or not device.is_active:
            close_code = status.WS_1008_POLICY_VIOLATION
        elif device.access_token_expires_at is not None:
            expires_at = device.access_token_expires_at
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)
            if datetime.now(timezone.utc) >= expires_at:
                close_code = WS_CLOSE_TOKEN_EXPIRED
                expired_device_id = device.id
            else:
                device_id = device.id
        else:
            device_id = device.id

    if close_code == WS_CLOSE_TOKEN_EXPIRED:
        # Accept then immediately close (without registering in ConnectionManager)
        # so real ASGI/Uvicorn WebSocket clients receive close frame 4001 instead
        # of Starlette/Uvicorn turning a pre-accept close into HTTP 403.
        logger.info(
            "WebSocket access token expired for device_id=%s; closing with code %d",
            expired_device_id,
            WS_CLOSE_TOKEN_EXPIRED,
        )
        await websocket.accept()
        await websocket.close(code=WS_CLOSE_TOKEN_EXPIRED, reason="token_expired")
        return

    if close_code is not None or device_id is None:
        logger.warning(
            "WebSocket auth rejected: invalid or inactive device (code=%d)",
            close_code or status.WS_1008_POLICY_VIOLATION,
        )
        await websocket.close(code=close_code or status.WS_1008_POLICY_VIOLATION)
        return

    await manager.connect(device_id, websocket)
    logger.info("WebSocket connected for device_id=%s", device_id)
    try:
        while True:
            raw = await websocket.receive_text()
            try:
                message = json.loads(raw)
            except json.JSONDecodeError:
                continue

            if message.get("type") != "command_ack":
                continue

            command_id = str(message.get("command_id") or "").strip()
            if not command_id:
                continue

            with _ws_db_session(websocket) as db:
                command = (
                    db.execute(
                        select(Command).where(
                            Command.id == command_id, Command.device_id == device_id
                        )
                    )
                    .scalar_one_or_none()
                )
                if command is None or command.status != "pending":
                    continue

                now = datetime.now(timezone.utc)
                if command.expires_at is not None:
                    cmd_expires = command.expires_at
                    if cmd_expires.tzinfo is None:
                        cmd_expires = cmd_expires.replace(tzinfo=timezone.utc)
                    if cmd_expires <= now:
                        command.status = "expired"
                        db.commit()
                        continue

                command.status = "acknowledged"
                command.acknowledged_at = now
                db.commit()
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(device_id, websocket)


async def push_urgent_command(device_id: str, message: dict) -> bool:
    """Push an urgent command to a connected Agent. Returns False if offline."""
    return await manager.send_to_device(device_id, message)
