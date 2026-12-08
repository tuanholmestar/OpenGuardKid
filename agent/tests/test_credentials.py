"""Tests for agent credential storage (DPAPI)."""

import base64
import os
import platform
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

from agent.storage.credentials import (
    save_device_token,
    load_device_token,
    delete_device_token,
    has_device_token,
    get_credential_path,
    CredentialStorageError,
    DPAPINotAvailableError,
)

IS_WINDOWS = platform.system() == "Windows"


class TestCredentialPath:
    """Tests for credential path resolution."""

    def test_get_credential_path_windows(self):
        """Test credential path on Windows."""
        with patch.dict(os.environ, {"LOCALAPPDATA": r"C:\Users\Test\AppData\Local"}, clear=True):
            with patch("os.name", "nt"):
                with patch("pathlib.Path.home", return_value=Path("/home/test")):
                    path = get_credential_path()
                    assert path == Path(r"C:\Users\Test\AppData\Local\OpenGuardKids\agent\credentials.bin")

    @pytest.mark.skipif(IS_WINDOWS, reason="PosixPath not available on Windows")
    def test_get_credential_path_unix(self):
        """Test credential path on Unix."""
        with patch.dict(os.environ, {"XDG_CONFIG_HOME": "/home/test/.config"}, clear=True):
            with patch("os.name", "posix"):
                with patch("pathlib.Path.home", return_value=Path("/home/test")):
                    path = get_credential_path()
                    assert path == Path("/home/test/.config/OpenGuardKids/agent/credentials.bin")


class TestCredentialStorageNonWindows:
    """Tests for credential storage on non-Windows (test fallback)."""

    def test_save_and_load_token_non_windows(self):
        """Test save/load on non-Windows uses base64 fallback."""
        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("agent.storage.credentials.get_credential_path", return_value=Path(tmpdir) / "credentials.bin"):
                with patch("os.name", "posix"):
                    with patch("sys.platform", "linux"):
                        token = "test-device-token-12345"
                        save_device_token(token)
                        loaded = load_device_token()
                        assert loaded == token

    def test_save_empty_token_raises(self):
        """Test saving empty token raises error."""
        with patch("os.name", "posix"):
            with patch("sys.platform", "linux"):
                with pytest.raises(CredentialStorageError, match="Cannot save empty token"):
                    save_device_token("")

    def test_load_token_not_exists(self):
        """Test loading token when not exists returns None."""
        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("agent.storage.credentials.get_credential_path", return_value=Path(tmpdir) / "credentials.bin"):
                with patch("os.name", "posix"):
                    with patch("sys.platform", "linux"):
                        loaded = load_device_token()
                        assert loaded is None

    def test_delete_token(self):
        """Test deleting token."""
        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("agent.storage.credentials.get_credential_path", return_value=Path(tmpdir) / "credentials.bin"):
                with patch("os.name", "posix"):
                    with patch("sys.platform", "linux"):
                        token = "test-token"
                        save_device_token(token)
                        assert has_device_token() is True
                        result = delete_device_token()
                        assert result is True
                        assert has_device_token() is False
                        assert load_device_token() is None

    def test_delete_token_not_exists(self):
        """Test deleting token when not exists returns False."""
        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("agent.storage.credentials.get_credential_path", return_value=Path(tmpdir) / "credentials.bin"):
                with patch("os.name", "posix"):
                    with patch("sys.platform", "linux"):
                        result = delete_device_token()
                        assert result is False


class TestCredentialStorageWindows:
    """Tests for credential storage on Windows (mocked DPAPI)."""

    @pytest.fixture
    def mock_dpapi(self):
        """Mock DPAPI functions."""
        with patch("agent.storage.credentials._protect_data_simple") as mock_protect:
            with patch("agent.storage.credentials._unprotect_data") as mock_unprotect:
                with patch("os.name", "nt"):
                    with patch("sys.platform", "win32"):
                        mock_protect.return_value = b"encrypted-data"
                        mock_unprotect.return_value = b"test-token"
                        yield mock_protect, mock_unprotect

    def test_save_token_windows_calls_dpapi(self, mock_dpapi):
        """Test save_token calls DPAPI on Windows."""
        mock_protect, _ = mock_dpapi
        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("agent.storage.credentials.get_credential_path", return_value=Path(tmpdir) / "credentials.bin"):
                token = "test-token"
                save_device_token(token)
                mock_protect.assert_called_once_with(token.encode("utf-8"))

    def test_load_token_windows_calls_dpapi(self, mock_dpapi):
        """Test load_token calls DPAPI on Windows."""
        _, mock_unprotect = mock_dpapi
        with tempfile.TemporaryDirectory() as tmpdir:
            cred_path = Path(tmpdir) / "credentials.bin"
            with patch("agent.storage.credentials.get_credential_path", return_value=cred_path):
                # Write dummy encrypted data
                cred_path.write_bytes(b"encrypted-data")
                loaded = load_device_token()
                assert loaded == "test-token"
                mock_unprotect.assert_called_once_with(b"encrypted-data")

    def test_dpapi_protect_failure_raises(self, mock_dpapi):
        """Test DPAPI protect failure raises CredentialStorageError."""
        mock_protect, _ = mock_dpapi
        mock_protect.side_effect = CredentialStorageError("DPAPI failed")
        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("agent.storage.credentials.get_credential_path", return_value=Path(tmpdir) / "credentials.bin"):
                with patch("os.name", "nt"):
                    with patch("sys.platform", "win32"):
                        with pytest.raises(CredentialStorageError):
                            save_device_token("token")

    def test_dpapi_unprotect_failure_raises(self, mock_dpapi):
        """Test DPAPI unprotect failure raises CredentialStorageError."""
        _, mock_unprotect = mock_dpapi
        mock_unprotect.side_effect = CredentialStorageError("DPAPI failed")
        with tempfile.TemporaryDirectory() as tmpdir:
            cred_path = Path(tmpdir) / "credentials.bin"
            with patch("agent.storage.credentials.get_credential_path", return_value=cred_path):
                with patch("os.name", "nt"):
                    with patch("sys.platform", "win32"):
                        cred_path.write_bytes(b"encrypted-data")
                        with pytest.raises(CredentialStorageError):
                            load_device_token()

    def test_has_device_token(self, mock_dpapi):
        """Test has_device_token checks file existence."""
        with tempfile.TemporaryDirectory() as tmpdir:
            cred_path = Path(tmpdir) / "credentials.bin"
            with patch("agent.storage.credentials.get_credential_path", return_value=cred_path):
                with patch("os.name", "nt"):
                    with patch("sys.platform", "win32"):
                        assert has_device_token() is False
                        cred_path.write_bytes(b"data")
                        assert has_device_token() is True