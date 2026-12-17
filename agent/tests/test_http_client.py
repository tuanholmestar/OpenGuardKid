"""Tests for agent HTTP client."""

import json
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from agent.core.http_client import (
    HTTPClient,
    AgentHTTPError,
    AgentConnectionError,
    AgentTimeoutError,
    AgentAPIError,
)


class TestHTTPClient:
    """Tests for HTTPClient."""

    @pytest.fixture
    def client(self):
        """Create HTTPClient instance."""
        return HTTPClient(
            base_url="http://localhost:8000",
            timeout=10.0,
            agent_version="0.1.0",
        )

    def test_init(self, client):
        """Test client initialization."""
        assert client.base_url == "http://localhost:8000"
        assert client.timeout == 10.0
        assert client.agent_version == "0.1.0"

    def test_build_url(self, client):
        """Test URL building."""
        assert client._build_url("/api/test") == "http://localhost:8000/api/test"
        assert client._build_url("api/test") == "http://localhost:8000/api/test"

    def test_get_headers_without_token(self, client):
        """Test headers without device token."""
        headers = client._get_headers()
        assert headers["User-Agent"] == "OpenGuardKids-Agent/0.1.0"
        assert headers["Accept"] == "application/json"
        assert headers["Content-Type"] == "application/json"
        assert "Authorization" not in headers

    def test_get_headers_with_token(self, client):
        """Test headers with device token."""
        headers = client._get_headers(device_token="test-token")
        assert headers["Authorization"] == "Bearer test-token"

    def test_get_headers_with_extra(self, client):
        """Test headers with extra headers."""
        headers = client._get_headers(extra_headers={"X-Custom": "value"})
        assert headers["X-Custom"] == "value"


class TestHTTPClientRequests:
    """Tests for HTTPClient request methods (mocked)."""

    @pytest.fixture
    def mock_client(self):
        """Create HTTPClient with mocked httpx client."""
        client = HTTPClient(base_url="http://localhost:8000", timeout=10.0)
        client._client = AsyncMock()
        return client

    @pytest.mark.asyncio
    async def test_get_success(self, mock_client):
        """Test successful GET request."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.content = b'{"result": "ok"}'
        mock_response.json.return_value = {"result": "ok"}
        mock_client._client.request.return_value = mock_response

        result = await mock_client.get("/test")

        assert result == {"result": "ok"}
        mock_client._client.request.assert_called_once()

    @pytest.mark.asyncio
    async def test_post_success(self, mock_client):
        """Test successful POST request."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.content = b'{"result": "created"}'
        mock_response.json.return_value = {"result": "created"}
        mock_client._client.request.return_value = mock_response

        result = await mock_client.post("/test", {"key": "value"})

        assert result == {"result": "created"}

    @pytest.mark.asyncio
    async def test_timeout_error(self, mock_client):
        """Test timeout error handling."""
        mock_client._client.request.side_effect = httpx.TimeoutException("Timeout")

        with pytest.raises(AgentTimeoutError, match="timed out"):
            await mock_client.get("/test")

    @pytest.mark.asyncio
    async def test_connection_error(self, mock_client):
        """Test connection error handling."""
        mock_client._client.request.side_effect = httpx.ConnectError("Connection failed")

        with pytest.raises(AgentConnectionError, match="Failed to connect"):
            await mock_client.get("/test")

    @pytest.mark.asyncio
    async def test_request_error(self, mock_client):
        """Test generic request error handling."""
        mock_client._client.request.side_effect = httpx.RequestError("Request failed")

        with pytest.raises(AgentHTTPError, match="Request failed"):
            await mock_client.get("/test")

    @pytest.mark.asyncio
    async def test_401_unauthorized(self, mock_client):
        """Test 401 error handling."""
        mock_response = MagicMock()
        mock_response.status_code = 401
        mock_response.content = b'{"detail": "Invalid token"}'
        mock_response.json.return_value = {"detail": "Invalid token"}
        mock_client._client.request.return_value = mock_response

        with pytest.raises(AgentAPIError) as exc_info:
            await mock_client.get("/test")

        assert exc_info.value.status_code == 401

    @pytest.mark.asyncio
    async def test_403_forbidden(self, mock_client):
        """Test 403 error handling."""
        mock_response = MagicMock()
        mock_response.status_code = 403
        mock_response.content = b'{"detail": "Invalid origin"}'
        mock_response.json.return_value = {"detail": "Invalid origin"}
        mock_client._client.request.return_value = mock_response

        with pytest.raises(AgentAPIError) as exc_info:
            await mock_client.get("/test")

        assert exc_info.value.status_code == 403

    @pytest.mark.asyncio
    async def test_404_not_found(self, mock_client):
        """Test 404 error handling."""
        mock_response = MagicMock()
        mock_response.status_code = 404
        mock_response.content = b'{"detail": "Not found"}'
        mock_response.json.return_value = {"detail": "Not found"}
        mock_client._client.request.return_value = mock_response

        with pytest.raises(AgentAPIError) as exc_info:
            await mock_client.get("/test")

        assert exc_info.value.status_code == 404

    @pytest.mark.asyncio
    async def test_410_gone(self, mock_client):
        """Test 410 error handling."""
        mock_response = MagicMock()
        mock_response.status_code = 410
        mock_response.content = b'{"detail": "Expired"}'
        mock_response.json.return_value = {"detail": "Expired"}
        mock_client._client.request.return_value = mock_response

        with pytest.raises(AgentAPIError) as exc_info:
            await mock_client.get("/test")

        assert exc_info.value.status_code == 410

    @pytest.mark.asyncio
    async def test_422_unprocessable(self, mock_client):
        """Test 422 error handling."""
        mock_response = MagicMock()
        mock_response.status_code = 422
        mock_response.content = b'{"detail": "Invalid code"}'
        mock_response.json.return_value = {"detail": "Invalid code"}
        mock_client._client.request.return_value = mock_response

        with pytest.raises(AgentAPIError) as exc_info:
            await mock_client.get("/test")

        assert exc_info.value.status_code == 422

    @pytest.mark.asyncio
    async def test_500_server_error(self, mock_client):
        """Test 500 error handling."""
        mock_response = MagicMock()
        mock_response.status_code = 500
        mock_response.content = b'{"detail": "Internal error"}'
        mock_response.json.return_value = {"detail": "Internal error"}
        mock_client._client.request.return_value = mock_response

        with pytest.raises(AgentAPIError) as exc_info:
            await mock_client.get("/test")

        assert exc_info.value.status_code == 500

    @pytest.mark.asyncio
    async def test_invalid_json_response(self, mock_client):
        """Test handling of invalid JSON response."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.content = b"not json"
        mock_response.text = "not json"
        mock_response.json.side_effect = json.JSONDecodeError("Expecting value", "", 0)
        mock_client._client.request.return_value = mock_response

        result = await mock_client.get("/test")
        assert result == {"raw": "not json"}

    @pytest.mark.asyncio
    async def test_empty_response(self, mock_client):
        """Test handling of empty response."""
        mock_response = MagicMock()
        mock_response.status_code = 204
        mock_response.content = b""
        mock_response.json.return_value = {}
        mock_client._client.request.return_value = mock_response

        result = await mock_client.get("/test")
        assert result == {}