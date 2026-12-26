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
