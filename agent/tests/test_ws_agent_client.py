"""Tests for WebSocketAgentClient auto-reconnect and token security (Phase 1 critical fixes)."""

import asyncio
import json
import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from agent.service.ws_agent_client import WebSocketAgentClient, UrgentCommand


def _make_mock_ws(open=True):
    """Create a mock WebSocket that supports async iteration and send."""
    ws = MagicMock()
    ws.open = open
    ws.send = AsyncMock()
    ws.close = AsyncMock()
    # async for raw in ws: yields nothing by default (immediate close)
    ws.__aiter__ = MagicMock(return_value=iter([]))
    return ws


@pytest.mark.asyncio
async def test_url_contains_no_token():
    """Agent client URL must not contain the device token."""
    client = WebSocketAgentClient(
        ws_url="http://localhost:8000",
        device_token="secret-token-123",
    )
    url = client._url()
    assert "secret-token-123" not in url
    assert "token=" not in url
    assert url == "ws://localhost:8000/ws/agent"


@pytest.mark.asyncio
async def test_headers_contain_bearer_token():
    """Device token is sent via Authorization header, not URL."""
    client = WebSocketAgentClient(
        ws_url="http://localhost:8000",
        device_token="my-token",
    )
    headers = client._headers()
    assert headers["Authorization"] == "Bearer my-token"


@pytest.mark.asyncio
async def test_connect_starts_background_task():
    """connect() starts a background task and returns True."""
    client = WebSocketAgentClient(
        ws_url="http://localhost:8000",
        device_token="tok",
    )
    with patch("agent.service.ws_agent_client.ws_client.connect") as mock_connect:
        # Make connect return an async iterator that yields nothing
        async def empty_iter(*args, **kwargs):
            return
            yield
        mock_connect.return_value = empty_iter()
        result = await client.connect()
        assert result is True
        assert client._task is not None
        await client.disconnect()


@pytest.mark.asyncio
async def test_duplicate_connect_ignored():
    """Calling connect() twice does not create a second task."""
    client = WebSocketAgentClient(
        ws_url="http://localhost:8000",
        device_token="tok",
    )
    with patch("agent.service.ws_agent_client.ws_client.connect") as mock_connect:
        async def empty_iter(*args, **kwargs):
            return
            yield
        mock_connect.return_value = empty_iter()
        await client.connect()
        first_task = client._task
        result = await client.connect()
        assert result is True
        assert client._task is first_task
        await client.disconnect()


@pytest.mark.asyncio
async def test_invalid_token_no_reconnect():
    """Invalid token (401/403) sets auth_failed and stops reconnecting."""
    import websockets

    client = WebSocketAgentClient(
        ws_url="http://localhost:8000",
        device_token="bad-token",
    )

    # Simulate InvalidStatus with 401
    exc = websockets.InvalidStatus(MagicMock())
    exc.response = MagicMock()
    exc.response.status_code = 401

    with patch("agent.service.ws_agent_client.ws_client.connect") as mock_connect:
        async def failing_iter(*args, **kwargs):
            raise exc
            yield
        mock_connect.return_value = failing_iter()
        await client.connect()
        # Give the loop time to process
        await asyncio.sleep(0.1)
        assert client._auth_failed is True
        await client.disconnect()


@pytest.mark.asyncio
async def test_disconnect_stops_reconnect():
    """disconnect() stops the reconnect loop."""
    client = WebSocketAgentClient(
        ws_url="http://localhost:8000",
        device_token="tok",
    )
    with patch("agent.service.ws_agent_client.ws_client.connect") as mock_connect:
        async def empty_iter(*args, **kwargs):
            return
            yield
        mock_connect.return_value = empty_iter()
        await client.connect()
        await client.disconnect()
        assert client._running is False
        assert client._task is None


@pytest.mark.asyncio
async def test_shutdown_during_reconnect():
    """disconnect() during reconnect loop stops cleanly."""
    client = WebSocketAgentClient(
        ws_url="http://localhost:8000",
        device_token="tok",
    )
    with patch("agent.service.ws_agent_client.ws_client.connect") as mock_connect:
        async def slow_iter(*args, **kwargs):
            await asyncio.sleep(10)  # simulate slow connection
            yield
        mock_connect.return_value = slow_iter()
        await client.connect()
        await asyncio.sleep(0.05)
        await client.disconnect()
        assert client._running is False


@pytest.mark.asyncio
async def test_send_ack_records_latency():
    """send_ack records ACK latency when connected."""
    client = WebSocketAgentClient(
        ws_url="http://localhost:8000",
        device_token="tok",
    )
    mock_ws = _make_mock_ws(open=True)
    client._websocket = mock_ws
    client._pending_acks["cmd-1"] = client._pending_acks.get("cmd-1") or __import__(
        "agent.service.ws_agent_client", fromlist=["AckLatencyRecord"]
    ).AckLatencyRecord(
        command_id="cmd-1", command_type="lock", received_at=time.monotonic() - 0.1
    )

    result = await client.send_ack("cmd-1")
    assert result is True
    assert mock_ws.send.called
    assert len(client.latency_records) == 1
    assert client.latency_records[0].latency_seconds is not None
    assert client.latency_records[0].latency_seconds < 5.0


@pytest.mark.asyncio
async def test_send_ack_when_disconnected_returns_false():
    """send_ack returns False when not connected."""
    client = WebSocketAgentClient(
        ws_url="http://localhost:8000",
        device_token="tok",
    )
    result = await client.send_ack("cmd-1")
    assert result is False


@pytest.mark.asyncio
async def test_no_duplicate_connection_count():
    """connection_count tracks successful connections (no duplicates from single connect)."""
    client = WebSocketAgentClient(
        ws_url="http://localhost:8000",
        device_token="tok",
    )
    with patch("agent.service.ws_agent_client.ws_client.connect") as mock_connect:
        async def empty_iter(*args, **kwargs):
            return
            yield
        mock_connect.return_value = empty_iter()
        await client.connect()
        await asyncio.sleep(0.1)
        # Single connect() should result in at most 1 connection attempt
        assert client._connection_count <= 1
        await client.disconnect()


@pytest.mark.asyncio
async def test_ws_uri_passes_ssl_none_and_skips_tls_preflight():
    """ws:// URIs must pass ssl=None to websockets.connect (websockets 17+ compatibility)."""
    client = WebSocketAgentClient(
        ws_url="http://192.168.189.1:8000",
        device_token="tok",
        env="production",
    )
    assert client._ssl_context is None

    with (
        patch("agent.service.ws_agent_client.verify_tls_pinning") as mock_verify_tls,
        patch("agent.service.ws_agent_client.ws_client.connect") as mock_connect,
    ):
        async def empty_iter(*args, **kwargs):
            return
            yield

        mock_connect.side_effect = lambda *args, **kwargs: empty_iter()
        await client.connect()
        await asyncio.sleep(0.05)

        mock_verify_tls.assert_not_called()
        mock_connect.assert_called_once()
        assert mock_connect.call_args.args[0] == "ws://192.168.189.1:8000/ws/agent"
        assert mock_connect.call_args.kwargs["ssl"] is None
        await client.disconnect()


@pytest.mark.asyncio
async def test_wss_uri_passes_ssl_context_and_runs_tls_preflight():
    """wss:// URIs build SSLContext, pass it to websockets.connect, and run TLS pin preflight."""
    import ssl

    client = WebSocketAgentClient(
        ws_url="https://api.openguard.local",
        device_token="tok",
        tls_pins_sha256="PIN123",
        env="production",
    )
    assert isinstance(client._ssl_context, ssl.SSLContext)

    with (
        patch("agent.service.ws_agent_client.verify_tls_pinning") as mock_verify_tls,
        patch("agent.service.ws_agent_client.ws_client.connect") as mock_connect,
    ):
        async def empty_iter(*args, **kwargs):
            return
            yield

        mock_connect.side_effect = lambda *args, **kwargs: empty_iter()
        await client.connect()
        await asyncio.sleep(0.05)

        mock_verify_tls.assert_called_once_with(
            "https://api.openguard.local/ws/agent",
            pins="PIN123",
            env="production",
        )
        mock_connect.assert_called_once()
        assert mock_connect.call_args.args[0] == "wss://api.openguard.local/ws/agent"
        assert isinstance(mock_connect.call_args.kwargs["ssl"], ssl.SSLContext)
        await client.disconnect()


@pytest.mark.asyncio
async def test_websockets_v14_state_open_without_open_attr():
    """Real websockets.protocol.State.OPEN (without .open attr) works for is_connected and send_ack."""
    from websockets.protocol import State

    class _V17Connection:
        def __init__(self, state):
            self.state = state
            self.sent = []

        async def send(self, payload):
            self.sent.append(payload)

        async def close(self):
            self.state = State.CLOSED

    client = WebSocketAgentClient(
        ws_url="http://localhost:8000",
        device_token="tok",
    )
    conn = _V17Connection(State.OPEN)
    assert not hasattr(conn, "open")
    client._websocket = conn

    assert client.is_connected is True
    assert await client.send_ack("cmd-v17") is True
    assert len(conn.sent) == 1
    assert json.loads(conn.sent[0])["command_id"] == "cmd-v17"

    conn.state = State.CLOSED
    assert client.is_connected is False
    assert await client.send_ack("cmd-v17-closed") is False


@pytest.mark.asyncio
async def test_ws_client_reads_updated_token_from_token_provider_on_reconnect():
    """On reconnect after ConnectionClosed, WebSocketAgentClient fetches a fresh token from token_provider."""
    import websockets
    from websockets.frames import Close

    current_token = {"value": "tok-initial"}
    observed_auth_headers = []

    class _DroppingWS:
        def __init__(self, should_drop: bool):
            self._should_drop = should_drop

        def __aiter__(self):
            return self

        async def __anext__(self):
            if self._should_drop:
                # Simulate token rotation happening before reconnect
                current_token["value"] = "tok-refreshed"
                raise websockets.ConnectionClosed(Close(1006, "network drop"), None)
            await asyncio.sleep(10)
            raise StopAsyncIteration

        async def close(self):
            pass

    client = WebSocketAgentClient(
        ws_url="http://localhost:8000",
        device_token="tok-initial",
        token_provider=lambda: current_token["value"],
        max_reconnect_delay=0.01,
    )

    attempt = {"count": 0}
    second_connect = asyncio.Event()

    def _fake_connect(url, **kwargs):
        observed_auth_headers.append(kwargs["additional_headers"]["Authorization"])
        attempt["count"] += 1
        idx = attempt["count"]

        async def _gen():
            if idx == 1:
                yield _DroppingWS(should_drop=True)
            else:
                second_connect.set()
                yield _DroppingWS(should_drop=False)

        return _gen()

    with patch("agent.service.ws_agent_client.ws_client.connect", side_effect=_fake_connect):
        await client.connect()
        await asyncio.wait_for(second_connect.wait(), timeout=2.0)
        await client.disconnect()

    assert observed_auth_headers == ["Bearer tok-initial", "Bearer tok-refreshed"]
