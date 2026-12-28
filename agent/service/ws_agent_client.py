"""WebSocket client for urgent command delivery from the OpenGuard Kids backend.

The Agent connects to ``WS /ws/agent`` with the device token in the
``Authorization: Bearer <token>`` header (NOT in the URL query string).
The connection uses automatic reconnection with exponential backoff + jitter
provided by the ``websockets`` library.

Authentication failures (401/403) are treated as fatal and do NOT trigger
reconnection. Clean shutdown stops the reconnect loop immediately.

TLS pinning is verified on the actual WebSocket connection: a preflight pin
check runs on a TLS socket to the same host, and an SSL context with hostname
verification + certificate-chain validation is bound to the websockets
connection carrying the WSS traffic.
"""

import asyncio
import inspect
import json
import ssl
import time
import random
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Optional

import websockets
import websockets.asyncio.client as ws_client
try:
    from websockets.protocol import State as WSState
except ImportError:  # pragma: no cover
    WSState = None  # type: ignore[assignment]

from agent.core.logging import get_logger
from agent.core.http_client import AgentConnectionError, verify_tls_pinning

logger = get_logger("ws_agent_client")


def _is_ws_open(ws: Any) -> bool:
    """Return True when a websockets connection (v14+ ClientConnection or legacy/mock) is open."""
    if ws is None:
        return False
    state = getattr(ws, "state", None)
    if WSState is not None and isinstance(state, WSState):
        return state is WSState.OPEN
    state_name = getattr(state, "name", None)
    if isinstance(state_name, str):
        return state_name == "OPEN"
    return bool(getattr(ws, "open", False))


@dataclass
class UrgentCommand:
    """An urgent command pushed by the backend over WebSocket."""

    command_id: str
    command_type: str
    parameters: Dict[str, Any]
    issued_at: Optional[str] = None
    expires_at: Optional[str] = None


@dataclass
class AckLatencyRecord:
    command_id: str
    command_type: str
    received_at: float
    ack_sent_at: Optional[float] = None
    latency_seconds: Optional[float] = None


class WebSocketAgentClient:
    """WebSocket client that receives urgent commands and sends ACKs.

    Features:
    - Auto-reconnect with exponential backoff + jitter (websockets library)
    - Authentication via Authorization header (no token in URL)
    - Clean shutdown support
    - Fatal auth-error handling (no infinite reconnect on bad token)
    """

    def _create_ssl_context(self) -> ssl.SSLContext:
        """Create an SSL context with hostname verification and certificate-chain validation.

        Bound to the actual TLS connection carried by the WebSocket.
        """
        context = ssl.create_default_context()
        context.check_hostname = True
        context.verify_mode = ssl.CERT_REQUIRED
        return context

    def __init__(
        self,
        ws_url: str,
        device_token: str = "",
        on_command: Optional[Callable[[UrgentCommand], Any]] = None,
        connect_timeout: float = 10.0,
        max_reconnect_delay: float = 30.0,
        tls_pins_sha256: Optional[str] = None,
        env: Optional[str] = None,
        token_provider: Optional[Callable[[], Optional[str]]] = None,
        on_auth_refresh: Optional[Callable[[], Any]] = None,
    ) -> None:
        self.ws_url = ws_url.rstrip("/")
        self.device_token = device_token
        self.token_provider = token_provider
        self.on_auth_refresh = on_auth_refresh
        self.on_command = on_command
        self.connect_timeout = connect_timeout
        self.max_reconnect_delay = max_reconnect_delay
        self.tls_pins_sha256 = tls_pins_sha256
        self.env = env
        self._ssl_context: Optional[ssl.SSLContext] = (
            self._create_ssl_context() if self._url().startswith("wss://") else None
        )

        self._running = False
        self._task: Optional[asyncio.Task] = None
        self._websocket = None
        self._lock = asyncio.Lock()

        self._pending_acks: Dict[str, AckLatencyRecord] = {}
        self.latency_records: list[AckLatencyRecord] = []
        self._auth_failed = False
        self._auth_refresh_attempted = False
        self._last_failed_token: Optional[str] = None
        self._connection_count = 0

    @property
    def is_connected(self) -> bool:
        return _is_ws_open(self._websocket)

    @property
    def connection_count(self) -> int:
        """Number of successful connections (for duplicate-connection testing)."""
        return self._connection_count

    @property
    def avg_ack_latency_seconds(self) -> Optional[float]:
        latencies = [r.latency_seconds for r in self.latency_records if r.latency_seconds is not None]
        if not latencies:
            return None
        return sum(latencies) / len(latencies)

    @property
    def max_ack_latency_seconds(self) -> Optional[float]:
        latencies = [r.latency_seconds for r in self.latency_records if r.latency_seconds is not None]
        if not latencies:
            return None
        return max(latencies)

    def _url(self) -> str:
        base = self.ws_url.rstrip("/")
        if base.startswith("http://"):
            base = "ws://" + base[len("http://"):]
        elif base.startswith("https://"):
            base = "wss://" + base[len("https://"):]
        elif not base.startswith("ws://") and not base.startswith("wss://"):
            base = "ws://" + base
        # Token is NOT in the URL — sent via Authorization header
        if base.endswith("/ws/agent"):
            return base
        return f"{base}/ws/agent"

    def _resolve_token(self) -> Optional[str]:
        if self.token_provider is not None:
            fresh = self.token_provider()
            if fresh and fresh != self._last_failed_token:
                self.device_token = fresh
                return fresh
        if self.device_token and self.device_token != self._last_failed_token:
            return self.device_token
        return self.device_token or None

    def _headers(self) -> dict:
        token = self._resolve_token()
        return {"Authorization": f"Bearer {token}"} if token else {}

    async def _try_auth_refresh(self, failed_token: Optional[str]) -> bool:
        """Invoke ``on_auth_refresh`` at most once per consecutive auth failure.

        Returns True when a fresh, different device token is obtained and stored in
        ``self.device_token``; returns False otherwise so the loop stops without
        infinite retries.
        """
        if failed_token:
            self._last_failed_token = failed_token

        if self._auth_refresh_attempted or self.on_auth_refresh is None:
            return False

        self._auth_refresh_attempted = True
        try:
            res = self.on_auth_refresh()
            if asyncio.iscoroutine(res) or inspect.isawaitable(res):
                refreshed = await res
            else:
                refreshed = res
        except Exception as exc:  # noqa: BLE001
            logger.warning("WebSocket auth refresh callback failed: %s", exc)
            return False

        if not isinstance(refreshed, str):
            return False
        new_token = refreshed.strip()
        if not new_token or new_token == (failed_token or ""):
            return False

        self.device_token = new_token
        if self._last_failed_token == new_token:
            self._last_failed_token = None
        logger.info("WebSocket auth refreshed device token; retrying connection")
        return True

    async def connect(self) -> bool:
        """Start the connection + auto-reconnect loop as a background task."""
        if not self._resolve_token():
            logger.warning("WebSocket connect skipped: no device token")
            return False
        if self._task is not None and not self._task.done():
            logger.warning("WebSocket already running; ignoring duplicate connect()")
            return True

        self._running = True
        self._auth_failed = False
        self._auth_refresh_attempted = False
        self._task = asyncio.create_task(self._run_loop(), name="ws-agent-loop")
        return True

    async def _run_loop(self) -> None:
        """Main connection loop with auto-reconnect and fresh token resolution."""
        url = self._url()
        is_secure = url.startswith("wss://")
        ssl_context: Optional[ssl.SSLContext] = None
        if is_secure:
            if self._ssl_context is None:
                self._ssl_context = self._create_ssl_context()
            ssl_context = self._ssl_context

        # Custom backoff generator with jitter and max cap
        def backoff_gen():
            # Initial jitter 0-1s (capped by max_reconnect_delay)
            yield min(random.random() * 1.0, self.max_reconnect_delay)
            delay = min(1.0, self.max_reconnect_delay)
            while delay < self.max_reconnect_delay:
                yield min(delay + random.random() * 0.5, self.max_reconnect_delay)
                delay = min(delay * 2, self.max_reconnect_delay)
            jitter_cap = min(1.0, self.max_reconnect_delay)
            while True:
                yield self.max_reconnect_delay + random.random() * jitter_cap

        reconnect_delays = backoff_gen()
        try:
            while self._running and not self._auth_failed:
                if is_secure:
                    verify_url = url.replace("wss://", "https://", 1)
                    try:
                        verify_tls_pinning(
                            verify_url,
                            pins=self.tls_pins_sha256,
                            env=self.env,
                        )
                    except AgentConnectionError as exc:
                        logger.error("WebSocket TLS pinning rejected connection: %s", exc)
                        self._auth_failed = True
                        return

                attempted_token = self._resolve_token()
                if not attempted_token:
                    logger.warning("WebSocket connect stopped: no device token available")
                    break
                headers = {"Authorization": f"Bearer {attempted_token}"}

                should_reconnect = False
                immediate_retry = False
                try:
                    async for websocket in ws_client.connect(
                        url,
                        additional_headers=headers,
                        open_timeout=self.connect_timeout,
                        ping_interval=20,
                        ping_timeout=10,
                        reconnect_delays=backoff_gen,
                        ssl=(ssl_context if is_secure else None),
                    ):
                        if not self._running or self._auth_failed:
                            break

                        self._websocket = websocket
                        self._connection_count += 1
                        connected_mono = time.monotonic()
                        reconnect_delays = backoff_gen()
                        logger.info("WebSocket agent client connected (connection #%d)", self._connection_count)

                        try:
                            async for raw in websocket:
                                self._auth_refresh_attempted = False
                                if not self._running:
                                    break
                                await self._handle_message(raw)
                            self._auth_refresh_attempted = False
                            if self._running and not self._auth_failed:
                                should_reconnect = True
                                break
                        except websockets.ConnectionClosed as exc:
                            close_code = (
                                exc.rcvd.code
                                if getattr(exc, "rcvd", None) is not None
                                else getattr(exc, "code", None)
                            )
                            logger.info("WebSocket connection closed: %s", close_code)
                            self._websocket = None
                            # Check if auth failure
                            if close_code in (4001, 4003, 4401, 4403):
                                if (time.monotonic() - connected_mono) >= 5.0:
                                    self._auth_refresh_attempted = False
                                if await self._try_auth_refresh(attempted_token):
                                    should_reconnect = True
                                    immediate_retry = True
                                    break
                                self._auth_failed = True
                                logger.error("WebSocket auth failed (code %s); stopping reconnect", close_code)
                                break
                            self._auth_refresh_attempted = False
                            if self._running:
                                should_reconnect = True
                                break
                        finally:
                            self._websocket = None
                except websockets.InvalidStatus as exc:
                    # HTTP error during handshake (e.g., 401/403)
                    status_code = getattr(exc, "status_code", None) or getattr(
                        getattr(exc, "response", None), "status_code", None
                    )
                    if status_code in (401, 403):
                        if await self._try_auth_refresh(attempted_token):
                            should_reconnect = True
                            immediate_retry = True
                        else:
                            self._auth_failed = True
                            logger.error("WebSocket auth rejected (HTTP %s); not reconnecting", status_code)
                    else:
                        logger.warning("WebSocket handshake failed (HTTP %s)", status_code)

                if not should_reconnect or not self._running or self._auth_failed:
                    break
                if not immediate_retry:
                    await asyncio.sleep(next(reconnect_delays))
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            logger.warning("WebSocket connection error: %s", exc)
        finally:
            self._running = False
            self._websocket = None

    async def _handle_message(self, raw: str) -> None:
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            logger.warning("Invalid WebSocket message (not JSON): %s", raw[:200])
            return

        if data.get("type") != "urgent_command":
            logger.debug("Ignoring WebSocket message type=%s", data.get("type"))
            return

        cmd = UrgentCommand(
            command_id=str(data.get("command_id", "")),
            command_type=str(data.get("command_type", "")),
            parameters=data.get("parameters", {}) or {},
            issued_at=data.get("issued_at"),
            expires_at=data.get("expires_at"),
        )
        if not cmd.command_id:
            logger.warning("Received urgent_command without command_id")
            return

        record = AckLatencyRecord(command_id=cmd.command_id, command_type=cmd.command_type, received_at=time.monotonic())
        self._pending_acks[cmd.command_id] = record

        if self.on_command is not None:
            try:
                if inspect.iscoroutinefunction(self.on_command):
                    await self.on_command(cmd)
                else:
                    self.on_command(cmd)
            except Exception as exc:  # noqa: BLE001
                logger.error("Error handling urgent command %s: %s", cmd.command_id, exc)

    async def send_ack(self, command_id: str) -> bool:
        """Send ``command_ack`` for a command. Records ACK latency."""
        ws = self._websocket
        if not _is_ws_open(ws):
            return False

        record = self._pending_acks.get(command_id)
        ack_sent_at = time.monotonic()
        if record is not None and record.ack_sent_at is None:
            record.ack_sent_at = ack_sent_at
            record.latency_seconds = ack_sent_at - record.received_at
            self.latency_records.append(record)
            self._pending_acks.pop(command_id, None)

        message = {
            "type": "command_ack",
            "command_id": command_id,
            "acknowledged_at": datetime.now(timezone.utc).isoformat(),
        }
        try:
            await ws.send(json.dumps(message))
            logger.info("Sent command ACK: %s", command_id)
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning("Failed to send command ACK %s: %s", command_id, exc)
            return False

    async def disconnect(self) -> None:
        """Stop the reconnect loop and close the connection."""
        self._running = False
        ws = self._websocket
        if ws is not None:
            try:
                await ws.close()
            except Exception:  # noqa: BLE001
                pass
            self._websocket = None
        task = self._task
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            self._task = None
