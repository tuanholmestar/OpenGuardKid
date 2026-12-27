"""Tests for agent HTTP client."""

import json
import ssl
from unittest.mock import AsyncMock, MagicMock, patch
from typing import Optional

import httpx
import pytest

from agent.core.http_client import (
    HTTPClient,
    AgentHTTPError,
    AgentConnectionError,
    AgentTimeoutError,
    AgentAPIError,
    certificate_pin_matches,
    certificate_is_current,
    spki_sha256_pin,
    verify_tls_pinning,
)
from agent.core import http_client as http_client_module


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


class TestCertificatePinning:
    def _self_signed_der(self, expired=False):
        from datetime import datetime, timedelta, timezone
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.x509.oid import NameOID

        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "openguard.local")])
        cert = (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(name)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(datetime.now(timezone.utc) - timedelta(days=60 if expired else 1))
            .not_valid_after(datetime.now(timezone.utc) - timedelta(days=1) if expired else datetime.now(timezone.utc) + timedelta(days=30))
            .sign(key, hashes.SHA256())
        )
        return cert.public_bytes(serialization.Encoding.DER)

    def test_correct_pin_matches(self):
        der = self._self_signed_der()
        pin = spki_sha256_pin(der)
        assert certificate_pin_matches(der, pin)

    def test_wrong_pin_rejected(self):
        der = self._self_signed_der()
        assert not certificate_pin_matches(der, "AAAA")

    def test_expired_certificate_rejected(self):
        der = self._self_signed_der(expired=True)
        assert not certificate_is_current(der)

    def test_missing_pin_rejected_in_production_https(self):
        with pytest.raises(AgentConnectionError):
            verify_tls_pinning("https://openguard.local", pins="", env="production")

    def test_http_does_not_require_tls_pin(self):
        verify_tls_pinning("http://localhost:8000", pins="", env="production")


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


class TestTokenRefresh:
    """Tests for HTTP 401 token refresh lifecycle."""

    @pytest.fixture
    def client_with_refresh(self):
        """Create HTTPClient with mocked httpx client and a refresh callback."""
        client = HTTPClient(base_url="http://localhost:8000", timeout=10.0)
        client._client = AsyncMock()
        refresh_calls = []

        async def refresh_callback() -> Optional[str]:
            refresh_calls.append(True)
            return "refreshed-token-123"

        client.set_refresh_callback(refresh_callback)
        return client, refresh_calls

    def _make_response(self, status_code: int, content: dict):
        resp = MagicMock()
        resp.status_code = status_code
        resp.content = json.dumps(content).encode()
        resp.json.return_value = content
        return resp

    @pytest.mark.asyncio
    async def test_401_refresh_success_then_retry_success(self, client_with_refresh):
        """HTTP 401 -> refresh succeeds -> request retries with new token -> 200."""
        client, refresh_calls = client_with_refresh
        first = self._make_response(401, {"detail": "Invalid token"})
        second = self._make_response(200, {"result": "ok"})
        client._client.request.side_effect = [first, second]

        result = await client.get("/test", device_token="old-token")

        assert result == {"result": "ok"}
        assert len(refresh_calls) == 1
        # First call with old token, retry with refreshed token
        assert client._client.request.call_count == 2
        first_call_headers = client._client.request.call_args_list[0][1]["headers"]
        second_call_headers = client._client.request.call_args_list[1][1]["headers"]
        assert first_call_headers["Authorization"] == "Bearer old-token"
        assert second_call_headers["Authorization"] == "Bearer refreshed-token-123"

    @pytest.mark.asyncio
    async def test_401_refresh_fails_no_retry(self, client_with_refresh):
        """HTTP 401 -> refresh returns None -> no retry -> 401 error raised."""
        client, refresh_calls = client_with_refresh

        async def failing_refresh() -> Optional[str]:
            return None

        client.set_refresh_callback(failing_refresh)
        first = self._make_response(401, {"detail": "Invalid token"})
        client._client.request.return_value = first

        with pytest.raises(AgentAPIError) as exc_info:
            await client.get("/test", device_token="old-token")

        assert exc_info.value.status_code == 401
        assert client._client.request.call_count == 1  # no retry

    @pytest.mark.asyncio
    async def test_401_refresh_callback_exception_no_retry(self, client_with_refresh):
        """HTTP 401 -> refresh callback raises -> no retry -> 401 error raised."""
        client, refresh_calls = client_with_refresh

        async def broken_refresh() -> Optional[str]:
            raise RuntimeError("refresh exploded")

        client.set_refresh_callback(broken_refresh)
        first = self._make_response(401, {"detail": "Invalid token"})
        client._client.request.return_value = first

        with pytest.raises(AgentAPIError) as exc_info:
            await client.get("/test", device_token="old-token")

        assert exc_info.value.status_code == 401
        assert client._client.request.call_count == 1  # no retry

    @pytest.mark.asyncio
    async def test_401_retry_also_401_no_infinite_loop(self, client_with_refresh):
        """HTTP 401 -> refresh succeeds -> retry also 401 -> no third attempt."""
        client, refresh_calls = client_with_refresh
        first = self._make_response(401, {"detail": "Invalid token"})
        second = self._make_response(401, {"detail": "Still invalid"})
        client._client.request.side_effect = [first, second]

        with pytest.raises(AgentAPIError) as exc_info:
            await client.get("/test", device_token="old-token")

        assert exc_info.value.status_code == 401
        assert len(refresh_calls) == 1  # only one refresh attempt
        assert client._client.request.call_count == 2  # original + one retry only

    @pytest.mark.asyncio
    async def test_no_refresh_on_non_401(self, client_with_refresh):
        """Non-401 error -> no refresh attempted."""
        client, refresh_calls = client_with_refresh
        first = self._make_response(500, {"detail": "Server error"})
        client._client.request.return_value = first

        with pytest.raises(AgentAPIError) as exc_info:
            await client.get("/test", device_token="old-token")

        assert exc_info.value.status_code == 500
        assert len(refresh_calls) == 0
        assert client._client.request.call_count == 1

    @pytest.mark.asyncio
    async def test_no_refresh_on_refresh_endpoint(self, client_with_refresh):
        """401 on /pairing/refresh -> no refresh (avoid refresh loop on refresh endpoint)."""
        client, refresh_calls = client_with_refresh
        first = self._make_response(401, {"detail": "Invalid refresh token"})
        client._client.request.return_value = first

        with pytest.raises(AgentAPIError) as exc_info:
            await client.post("/pairing/refresh", {"device_id": "d", "refresh_token": "r"}, device_token="old-token")

        assert exc_info.value.status_code == 401
        assert len(refresh_calls) == 0
        assert client._client.request.call_count == 1

    @pytest.mark.asyncio
    async def test_client_works_after_refresh(self, client_with_refresh):
        """HTTPClient remains usable after a successful refresh cycle."""
        client, refresh_calls = client_with_refresh
        first = self._make_response(401, {"detail": "Invalid token"})
        second = self._make_response(200, {"result": "ok"})
        client._client.request.side_effect = [first, second]

        result = await client.get("/test", device_token="old-token")
        assert result == {"result": "ok"}

        # Client can make another request afterward
        third = self._make_response(200, {"result": "still-ok"})
        client._client.request.return_value = third
        client._client.request.side_effect = None
        result2 = await client.post("/test", {"key": "value"}, device_token="refreshed-token-123")
        assert result2 == {"result": "still-ok"}
        assert client._client.request.call_count == 3


class TestTlsPinningOnConnection:
    """Tests verifying TLS pinning is bound to the actual connection, not just a helper."""

    def test_ssl_context_has_hostname_and_chain_validation(self):
        """HTTPClient creates an SSL context with hostname + chain verification."""
        client = HTTPClient(base_url="https://example.com")
        context = client._create_ssl_context()
        assert context.check_hostname is True
        assert context.verify_mode == ssl.CERT_REQUIRED

    @pytest.mark.asyncio
    async def test_async_client_receives_ssl_context(self):
        """httpx AsyncClient is constructed with verify=ssl_context (chain validation on real connection)."""
        client = HTTPClient(base_url="https://example.com")
        async with client:
            assert client._client is not None
            # httpx passes verify= to the transport -> httpcore pool stores _ssl_context
            transport = client._client._transport
            assert transport is not None
            pool = getattr(transport, "_pool", None)
            assert pool is not None
            ssl_context = getattr(pool, "_ssl_context", None)
            assert ssl_context is not None
            assert ssl_context.check_hostname is True
            assert ssl_context.verify_mode == ssl.CERT_REQUIRED

    def test_verify_tls_pinning_rejects_wrong_pin(self):
        """Wrong pin is rejected by the preflight check on a TLS connection."""
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.x509.oid import NameOID
        from datetime import datetime, timedelta, timezone
        from unittest.mock import patch

        # Generate a valid, current certificate with a known SPKI pin
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "example.com")])
        cert = (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(name)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(datetime.now(timezone.utc) - timedelta(days=1))
            .not_valid_after(datetime.now(timezone.utc) + timedelta(days=30))
            .sign(key, hashes.SHA256())
        )
        der = cert.public_bytes(serialization.Encoding.DER)

        class MockTLSSocket:
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
            def getpeercert(self, binary_form=True):
                return der

        class MockRawSocket:
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False

        with patch("socket.create_connection", return_value=MockRawSocket()):
            with patch("ssl.create_default_context") as mock_ctx:
                mock_context = MagicMock()
                mock_context.check_hostname = True
                mock_context.verify_mode = ssl.CERT_REQUIRED
                mock_context.wrap_socket.return_value = MockTLSSocket()
                mock_ctx.return_value = mock_context

                with pytest.raises(AgentConnectionError, match="pin mismatch"):
                    verify_tls_pinning("https://example.com", pins="WRONGPIN", env="production")

    def test_verify_tls_pinning_rejects_missing_pin_in_production(self):
        """Missing pin in production HTTPS is rejected."""
        with pytest.raises(AgentConnectionError):
            verify_tls_pinning("https://example.com", pins="", env="production")

    def test_verify_tls_pinning_accepts_correct_pin(self):
        """Pin-check helper accepts matching pin (helper-level test; live cert verified in VM)."""
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.x509.oid import NameOID
        from datetime import datetime, timedelta, timezone

        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "example.com")])
        cert = (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(name)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(datetime.now(timezone.utc) - timedelta(days=1))
            .not_valid_after(datetime.now(timezone.utc) + timedelta(days=30))
            .sign(key, hashes.SHA256())
        )
        der = cert.public_bytes(serialization.Encoding.DER)
        pin = spki_sha256_pin(der)
        assert certificate_pin_matches(der, pin)

    def test_http_endpoint_skips_tls_pin(self):
        """HTTP endpoints do not require TLS pinning."""
        # Should not raise
        verify_tls_pinning("http://localhost:8000", pins="", env="production")

    def test_pin_check_uses_same_host_as_request(self):
        """The preflight pin check targets the same host:port as the HTTP request."""
        with patch.object(http_client_module, "verify_tls_pinning") as mock_verify:
            client = HTTPClient(base_url="https://api.example.com:8443", timeout=5.0)
            client._client = AsyncMock()
            resp = MagicMock()
            resp.status_code = 200
            resp.content = b'{"ok": true}'
            resp.json.return_value = {"ok": True}
            client._client.request.return_value = resp

            import asyncio

            async def _run():
                await client.get("/path")

            asyncio.run(_run())

            mock_verify.assert_called_once()
            args = mock_verify.call_args
            assert args[0][0] == "https://api.example.com:8443"  # same base_url as request


class TestConcurrentTokenRefreshSerialization:
    """Tests ensuring concurrent refresh_device_tokens calls do not double-POST stale refresh tokens."""

    @pytest.mark.asyncio
    async def test_concurrent_refresh_device_tokens_serialized_single_post(self):
        import asyncio
        from agent.service import pairing as pairing_module

        creds = {
            "device_id": "dev-123",
            "access_token": "tok-old",
            "refresh_token": "ref-old",
        }
        post_calls = []

        class _FakeRefreshClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def post(self, endpoint, payload, **kwargs):
                post_calls.append((endpoint, dict(payload)))
                # Yield control so concurrent callers pile up waiting on the lock
                await asyncio.sleep(0.05)
                return {
                    "device_id": "dev-123",
                    "device_token": "tok-new",
                    "refresh_token": "ref-new",
                }

        caller_client = HTTPClient(base_url="http://localhost:8000", timeout=5.0)

        with (
            patch.object(pairing_module, "load_device_id", side_effect=lambda: creds["device_id"]),
            patch.object(pairing_module, "load_device_token", side_effect=lambda: creds["access_token"]),
            patch.object(pairing_module, "load_refresh_token", side_effect=lambda: creds["refresh_token"]),
            patch.object(pairing_module, "save_device_token", side_effect=lambda t: creds.__setitem__("access_token", t)),
            patch.object(pairing_module, "save_refresh_token", side_effect=lambda t: creds.__setitem__("refresh_token", t)),
            patch.object(pairing_module, "HTTPClient", _FakeRefreshClient),
        ):
            results = await asyncio.gather(
                pairing_module.refresh_device_tokens(caller_client, stale_access_token="tok-old"),
                pairing_module.refresh_device_tokens(caller_client, stale_access_token="tok-old"),
                pairing_module.refresh_device_tokens(caller_client),
            )

            # Even a staggered late caller passing the old failed token reuses tok-new without POSTing again
            late_result = await pairing_module.refresh_device_tokens(
                caller_client,
                stale_access_token="tok-old",
            )

        assert len(post_calls) == 1
        assert post_calls[0] == (
            "/pairing/refresh",
            {"device_id": "dev-123", "refresh_token": "ref-old"},
        )
        for res in [*results, late_result]:
            assert res.success is True
            assert res.device_token == "tok-new"
            assert res.refresh_token == "ref-new"