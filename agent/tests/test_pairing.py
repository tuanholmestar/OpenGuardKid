"""Tests for agent pairing service."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from agent.config import AgentConfig
from agent.core.http_client import AgentAPIError, AgentConnectionError, AgentTimeoutError
from agent.service.pairing import verify_pairing_code, check_pairing_status, clear_pairing, PairingResult


class TestVerifyPairingCode:
    """Tests for verify_pairing_code function."""

    @pytest.fixture
    def config(self):
        """Create test config for pairing."""
        return AgentConfig(
            backend_base_url="http://localhost:8000",
            agent_version="0.1.0",
            http_timeout_seconds=10.0,
            pairing_code="ABC123XY",
            child_id="child-123",
            device_name="Test Device",
            log_level="INFO",
            ed25519_public_key_pem=None,
            ed25519_key_id=None,
        )

    @pytest.fixture
    def mock_http_client(self):
        """Create mocked HTTPClient."""
        client = MagicMock()
        client.__aenter__ = AsyncMock(return_value=client)
        client.__aexit__ = AsyncMock(return_value=None)
        client.post = AsyncMock()
        return client

    @pytest.mark.asyncio
    async def test_verify_pairing_success(self, config, mock_http_client):
        """Test successful pairing verification."""
        mock_http_client.post.return_value = {
            "device": {"id": "device-123", "child_id": "child-123", "name": "Test Device"},
            "device_token": "test-device-token-12345",
            "state": {},
        }

        with patch("agent.service.pairing.load_device_token", return_value=None):
            with patch("agent.service.pairing.save_device_token") as mock_save:
                with patch("agent.service.pairing.save_device_id") as mock_save_id:
                    with patch("agent.service.pairing.save_child_id") as mock_save_child:
                        with patch("agent.service.pairing.HTTPClient", return_value=mock_http_client):
                            result = await verify_pairing_code(mock_http_client, config)

        assert result.success is True
        assert result.device_id == "device-123"
        assert result.device_token == "test-device-token-12345"
        assert result.child_id == "child-123"
        mock_save.assert_called_once_with("test-device-token-12345")
        mock_save_id.assert_called_once_with("device-123")
        mock_save_child.assert_called_once_with("child-123")

    @pytest.mark.asyncio
    async def test_verify_pairing_missing_config(self):
        """Test pairing fails with missing config."""
        config = AgentConfig(
            backend_base_url="http://localhost:8000",
            agent_version="0.1.0",
            http_timeout_seconds=10.0,
            pairing_code=None,
            child_id="child-123",
            device_name="Test Device",
            log_level="INFO",
            ed25519_public_key_pem=None,
            ed25519_key_id=None,
        )

        mock_client = MagicMock()
        result = await verify_pairing_code(mock_client, config)

        assert result.success is False
        assert "OGK_PAIRING_CODE is required" in result.error

    @pytest.mark.asyncio
    async def test_verify_pairing_already_paired(self, config, mock_http_client):
        """Test pairing fails when already paired."""
        with patch("agent.service.pairing.load_device_token", return_value="existing-token"):
            with patch("agent.service.pairing.HTTPClient", return_value=mock_http_client):
                result = await verify_pairing_code(mock_http_client, config)

        assert result.success is False
        assert "already paired" in result.error
        assert result.error_code == 409

    @pytest.mark.asyncio
    async def test_verify_pairing_timeout(self, config, mock_http_client):
        """Test pairing timeout handling."""
        mock_http_client.post.side_effect = AgentTimeoutError("Timeout")

        with patch("agent.service.pairing.load_device_token", return_value=None):
            with patch("agent.service.pairing.HTTPClient", return_value=mock_http_client):
                result = await verify_pairing_code(mock_http_client, config)

        assert result.success is False
        assert "timed out" in result.error.lower()
        assert result.error_code == 408

    @pytest.mark.asyncio
    async def test_verify_pairing_connection_error(self, config, mock_http_client):
        """Test pairing connection error handling."""
        mock_http_client.post.side_effect = AgentConnectionError("Cannot connect")

        with patch("agent.service.pairing.load_device_token", return_value=None):
            with patch("agent.service.pairing.HTTPClient", return_value=mock_http_client):
                result = await verify_pairing_code(mock_http_client, config)

        assert result.success is False
        assert "connect" in result.error.lower()
        assert result.error_code == 503

    @pytest.mark.asyncio
    async def test_verify_pairing_401_unauthorized(self, config, mock_http_client):
        """Test pairing 401 error handling."""
        mock_http_client.post.side_effect = AgentAPIError("Invalid token", status_code=401)

        with patch("agent.service.pairing.load_device_token", return_value=None):
            with patch("agent.service.pairing.HTTPClient", return_value=mock_http_client):
                result = await verify_pairing_code(mock_http_client, config)

        assert result.success is False
        assert result.error_code == 401

    @pytest.mark.asyncio
    async def test_verify_pairing_410_expired(self, config, mock_http_client):
        """Test pairing 410 (expired) error handling."""
        mock_http_client.post.side_effect = AgentAPIError("Pairing code expired", status_code=410)

        with patch("agent.service.pairing.load_device_token", return_value=None):
            with patch("agent.service.pairing.HTTPClient", return_value=mock_http_client):
                result = await verify_pairing_code(mock_http_client, config)

        assert result.success is False
        assert result.error_code == 410

    @pytest.mark.asyncio
    async def test_verify_pairing_422_invalid(self, config, mock_http_client):
        """Test pairing 422 (invalid/exhausted) error handling."""
        mock_http_client.post.side_effect = AgentAPIError("Invalid pairing code", status_code=422)

        with patch("agent.service.pairing.load_device_token", return_value=None):
            with patch("agent.service.pairing.HTTPClient", return_value=mock_http_client):
                result = await verify_pairing_code(mock_http_client, config)

        assert result.success is False
        assert result.error_code == 422

    @pytest.mark.asyncio
    async def test_verify_pairing_missing_device_token_in_response(self, config, mock_http_client):
        """Test pairing fails when response missing device_token."""
        mock_http_client.post.return_value = {
            "device": {"id": "device-123", "child_id": "child-123"},
            "state": {},
        }

        with patch("agent.service.pairing.load_device_token", return_value=None):
            with patch("agent.service.pairing.HTTPClient", return_value=mock_http_client):
                result = await verify_pairing_code(mock_http_client, config)

        assert result.success is False
        assert "missing device_token" in result.error

    @pytest.mark.asyncio
    async def test_verify_pairing_missing_device_id_in_response(self, config, mock_http_client):
        """Test pairing fails when response missing device.id."""
        mock_http_client.post.return_value = {
            "device": {"child_id": "child-123"},
            "device_token": "test-token",
            "state": {},
        }

        with patch("agent.service.pairing.load_device_token", return_value=None):
            with patch("agent.service.pairing.HTTPClient", return_value=mock_http_client):
                result = await verify_pairing_code(mock_http_client, config)

        assert result.success is False
        assert "missing device.id" in result.error

    @pytest.mark.asyncio
    async def test_verify_pairing_save_token_failure(self, config, mock_http_client):
        """Test pairing fails when saving token fails."""
        mock_http_client.post.return_value = {
            "device": {"id": "device-123", "child_id": "child-123"},
            "device_token": "test-token",
            "state": {},
        }

        with patch("agent.service.pairing.load_device_token", return_value=None):
            with patch("agent.service.pairing.save_device_token", side_effect=Exception("DPAPI failed")):
                with patch("agent.service.pairing.HTTPClient", return_value=mock_http_client):
                    result = await verify_pairing_code(mock_http_client, config)

        assert result.success is False
        assert "Failed to store credentials" in result.error


class TestCheckPairingStatus:
    """Tests for check_pairing_status function."""

    @pytest.mark.asyncio
    async def test_check_pairing_status_true(self):
        """Test status check when paired."""
        with patch("agent.service.pairing.has_device_token", return_value=True):
            config = AgentConfig(
                backend_base_url="http://localhost:8000",
                agent_version="0.1.0",
                http_timeout_seconds=10.0,
                pairing_code=None,
                child_id=None,
                device_name=None,
                log_level="INFO",
                ed25519_public_key_pem=None,
                ed25519_key_id=None,
            )
            result = await check_pairing_status(config)
            assert result is True

    @pytest.mark.asyncio
    async def test_check_pairing_status_false(self):
        """Test status check when not paired."""
        with patch("agent.service.pairing.has_device_token", return_value=False):
            config = AgentConfig(
                backend_base_url="http://localhost:8000",
                agent_version="0.1.0",
                http_timeout_seconds=10.0,
                pairing_code=None,
                child_id=None,
                device_name=None,
                log_level="INFO",
                ed25519_public_key_pem=None,
                ed25519_key_id=None,
            )
            result = await check_pairing_status(config)
            assert result is False


class TestClearPairing:
    """Tests for clear_pairing function."""

    @pytest.mark.asyncio
    async def test_clear_pairing(self):
        """Test clearing pairing data."""
        with patch("agent.service.pairing.delete_device_token") as mock_delete:
            with patch("agent.config.clear_pairing_data") as mock_clear:
                config = AgentConfig(
                    backend_base_url="http://localhost:8000",
                    agent_version="0.1.0",
                    http_timeout_seconds=10.0,
                    pairing_code=None,
                    child_id=None,
                    device_name=None,
                    log_level="INFO",
                    ed25519_public_key_pem=None,
                    ed25519_key_id=None,
                )
                result = await clear_pairing(config)
                assert result is True
                mock_delete.assert_called_once()
                mock_clear.assert_called_once()