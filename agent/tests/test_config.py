"""Tests for agent configuration."""

import os
import platform
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest

from agent.config import (
    AgentConfig,
    get_config_path,
    get_device_id_path,
    get_child_id_path,
    save_device_id,
    load_device_id,
    save_child_id,
    load_child_id,
    clear_pairing_data,
)

IS_WINDOWS = platform.system() == "Windows"


class TestAgentConfig:
    """Tests for AgentConfig."""

    def test_from_env_defaults(self):
        """Test loading config with defaults."""
        with patch.dict(os.environ, {}, clear=True):
            config = AgentConfig.from_env()

        assert config.backend_base_url == "http://localhost:8000"
        assert config.agent_version == "0.1.0"
        assert config.http_timeout_seconds == 10.0
        assert config.pairing_code is None
        assert config.child_id is None
        assert config.device_name is None
        assert config.log_level == "INFO"
        assert config.ed25519_public_key_pem is None
        assert config.ed25519_key_id is None

    def test_from_env_custom_values(self):
        """Test loading config with custom environment variables."""
        env = {
            "OGK_BACKEND_URL": "https://api.example.com",
            "OGK_AGENT_VERSION": "1.2.3",
            "OGK_HTTP_TIMEOUT": "30.0",
            "OGK_PAIRING_CODE": "ABC123XY",
            "OGK_CHILD_ID": "child-123",
            "OGK_DEVICE_NAME": "Test Device",
            "OGK_LOG_LEVEL": "DEBUG",
            "OGK_ED25519_PUBLIC_KEY_PEM": "test-key",
            "OGK_ED25519_KEY_ID": "key-v1",
        }
        with patch.dict(os.environ, env, clear=True):
            config = AgentConfig.from_env()

        assert config.backend_base_url == "https://api.example.com"
        assert config.agent_version == "1.2.3"
        assert config.http_timeout_seconds == 30.0
        assert config.pairing_code == "ABC123XY"
        assert config.child_id == "child-123"
        assert config.device_name == "Test Device"
        assert config.log_level == "DEBUG"
        assert config.ed25519_public_key_pem == "test-key"
        assert config.ed25519_key_id == "key-v1"

    def test_validate_for_pairing_success(self):
        """Test pairing validation with all required fields."""
        config = AgentConfig(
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
        config.validate_for_pairing()  # Should not raise

    def test_validate_for_pairing_missing_code(self):
        """Test pairing validation fails without pairing code."""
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
        with pytest.raises(ValueError, match="OGK_PAIRING_CODE is required"):
            config.validate_for_pairing()

    def test_validate_for_pairing_missing_child_id(self):
        """Test pairing validation fails without child ID."""
        config = AgentConfig(
            backend_base_url="http://localhost:8000",
            agent_version="0.1.0",
            http_timeout_seconds=10.0,
            pairing_code="ABC123XY",
            child_id=None,
            device_name="Test Device",
            log_level="INFO",
            ed25519_public_key_pem=None,
            ed25519_key_id=None,
        )
        with pytest.raises(ValueError, match="OGK_CHILD_ID is required"):
            config.validate_for_pairing()

    def test_validate_for_pairing_missing_device_name(self):
        """Test pairing validation fails without device name."""
        config = AgentConfig(
            backend_base_url="http://localhost:8000",
            agent_version="0.1.0",
            http_timeout_seconds=10.0,
            pairing_code="ABC123XY",
            child_id="child-123",
            device_name=None,
            log_level="INFO",
            ed25519_public_key_pem=None,
            ed25519_key_id=None,
        )
        with pytest.raises(ValueError, match="OGK_DEVICE_NAME is required"):
            config.validate_for_pairing()


class TestConfigPaths:
    """Tests for config path functions."""

    def test_get_config_path_windows(self):
        """Test config path on Windows."""
        with patch.dict(os.environ, {"LOCALAPPDATA": r"C:\Users\Test\AppData\Local"}, clear=True):
            with patch("os.name", "nt"):
                with patch("pathlib.Path.home", return_value=Path("/home/test")):
                    path = get_config_path()
                    assert path == Path(r"C:\Users\Test\AppData\Local\OpenGuardKids\agent")

    @pytest.mark.skipif(IS_WINDOWS, reason="PosixPath not available on Windows")
    def test_get_config_path_unix(self):
        """Test config path on Unix."""
        with patch.dict(os.environ, {"XDG_CONFIG_HOME": "/home/test/.config"}, clear=True):
            with patch("os.name", "posix"):
                with patch("pathlib.Path.home", return_value=Path("/home/test")):
                    path = get_config_path()
                    assert path == Path("/home/test/.config/OpenGuardKids\agent".replace("/", os.sep))


class TestDeviceIdStorage:
    """Tests for device ID storage."""

    def test_save_and_load_device_id(self):
        """Test saving and loading device ID."""
        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("agent.config.get_config_path", return_value=Path(tmpdir)):
                device_id = "test-device-123"
                save_device_id(device_id)
                loaded = load_device_id()
                assert loaded == device_id

    def test_load_device_id_not_exists(self):
        """Test loading device ID when not exists."""
        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("agent.config.get_config_path", return_value=Path(tmpdir)):
                loaded = load_device_id()
                assert loaded is None


class TestChildIdStorage:
    """Tests for child ID storage."""

    def test_save_and_load_child_id(self):
        """Test saving and loading child ID."""
        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("agent.config.get_config_path", return_value=Path(tmpdir)):
                child_id = "test-child-123"
                save_child_id(child_id)
                loaded = load_child_id()
                assert loaded == child_id

    def test_load_child_id_not_exists(self):
        """Test loading child ID when not exists."""
        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("agent.config.get_config_path", return_value=Path(tmpdir)):
                loaded = load_child_id()
                assert loaded is None


class TestClearPairingData:
    """Tests for clearing pairing data."""

    def test_clear_pairing_data(self):
        """Test clearing pairing data removes files."""
        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("agent.config.get_config_path", return_value=Path(tmpdir)):
                save_device_id("device-123")
                save_child_id("child-123")

                assert load_device_id() == "device-123"
                assert load_child_id() == "child-123"

                clear_pairing_data()

                assert load_device_id() is None
                assert load_child_id() is None