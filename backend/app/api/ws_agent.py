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
import json
from datetime import datetime, timezone
from typing import Dict

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.models import Command, Device
from backend.app.services.auth import _hash_token

router = APIRouter(tags=["Agent WebSocket"])



class ConnectionManager:
    """Tracks live WebSocket connections keyed by device_id."""

    def __init__(self) -> None:
        self._connections: Dict[str, WebSocket] = {}
        self._lock = asyncio.Lock()

    async def connect(self, device_id: str, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._connections[device_id] = websocket

    def disconnect(self, device_id: str) -> None:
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
            self.disconnect(device_id)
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
    return websocket.query_params.get("token")


@router.websocket("/ws/agent")
async def agent_websocket(
    websocket: WebSocket,
    db: Session = Depends(get_db),
) -> None:
    """WebSocket endpoint for the Windows Agent to receive urgent commands.

    Token is expected in the ``Authorization: Bearer <token>`` header.
    After authentication the connection stays open. Messages from the Agent
    with ``type == "command_ack"`` acknowledge a previously pushed command.
    """
    token = _extract_token(websocket)
    if not token:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    token_hash = _hash_token(token)
    device = (
        db.execute(select(Device).where(Device.device_token_hash == token_hash))
        .scalar_one_or_none()
    )
    if device is None or not device.is_active:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await manager.connect(device.id, websocket)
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

            command = (
                db.execute(
                    select(Command).where(
                        Command.id == command_id, Command.device_id == device.id
                    )
                )
                .scalar_one_or_none()
            )
            if command is None or command.status != "pending":
                continue

            now = datetime.now(timezone.utc)
            if command.expires_at and command.expires_at <= now:
                command.status = "expired"
                db.commit()
                continue

            command.status = "acknowledged"
            command.acknowledged_at = now
            db.commit()
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(device.id)


async def push_urgent_command(device_id: str, message: dict) -> bool:
    """Push an urgent command to a connected Agent. Returns False if offline."""
    return await manager.send_to_device(device_id, message)
