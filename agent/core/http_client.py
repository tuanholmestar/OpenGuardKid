"""HTTP client for agent-backend communication."""

import inspect
import json
import os
import ssl
import socket
import base64
import hashlib
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Dict, Optional
from urllib.parse import urljoin

import httpx
from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from agent.core.logging import get_logger

logger = get_logger("http_client")

MAX_TOKEN_REFRESH_RETRIES = 1


class AgentHTTPError(Exception):
    """Raised when HTTP request fails."""

    def __init__(
        self,
        message: str,
        status_code: Optional[int] = None,
        response_data: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(message)
        self.status_code = status_code
        self.response_data = response_data


class AgentConnectionError(AgentHTTPError):
    """Raised when connection to backend fails."""
    pass


class AgentTimeoutError(AgentHTTPError):
    """Raised when request times out."""
    pass


class AgentAPIError(AgentHTTPError):
    """Raised when API returns an error response."""
    pass


def spki_sha256_pin(certificate_der: bytes) -> str:
    cert = x509.load_der_x509_certificate(certificate_der)
    public_key_der = cert.public_key().public_bytes(
        encoding=Encoding.DER,
        format=PublicFormat.SubjectPublicKeyInfo,
    )
    return base64.b64encode(hashlib.sha256(public_key_der).digest()).decode("ascii")


def certificate_pin_matches(certificate_der: bytes, pins: str) -> bool:
    allowed = {pin.strip() for pin in pins.split(",") if pin.strip()}
    return spki_sha256_pin(certificate_der) in allowed


def certificate_is_current(certificate_der: bytes, now: Optional[datetime] = None) -> bool:
    cert = x509.load_der_x509_certificate(certificate_der)
    check = now or datetime.now(timezone.utc)
    not_before = cert.not_valid_before_utc
    not_after = cert.not_valid_after_utc
    return not_before <= check <= not_after


def verify_tls_pinning(base_url: str, pins: Optional[str] = None, env: Optional[str] = None) -> None:
    """Verify the HTTPS peer SPKI pin while retaining normal certificate validation."""
    from urllib.parse import urlparse

    parsed = urlparse(base_url)
    if parsed.scheme.lower() != "https":
        return

    configured = (pins if pins is not None else os.getenv("OGK_TLS_PINS_SHA256", "")).strip()
    env_name = (env if env is not None else os.getenv("OGK_ENV", "production")).strip().lower()
    if not configured:
        if env_name == "production":
            raise AgentConnectionError("Missing OGK_TLS_PINS_SHA256 in production HTTPS mode")
        return

    context = ssl.create_default_context()
    context.check_hostname = True
    context.verify_mode = ssl.CERT_REQUIRED
    with socket.create_connection((parsed.hostname, parsed.port or 443), timeout=5) as raw:
        with context.wrap_socket(raw, server_hostname=parsed.hostname) as tls:
            der = tls.getpeercert(binary_form=True)
            if not certificate_is_current(der):
                raise AgentConnectionError("TLS certificate is expired or not yet valid")
            if not certificate_pin_matches(der, configured):
                raise AgentConnectionError("TLS certificate public-key pin mismatch")


class HTTPClient:
    """HTTP client with timeout, error handling, and sensitive data protection."""

    def __init__(
        self,
        base_url: str,
        timeout: float = 10.0,
        agent_version: str = "0.1.0",
        tls_pins_sha256: Optional[str] = None,
        env: Optional[str] = None,
        refresh_callback: Optional[Callable[..., Awaitable[Optional[str]]]] = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.agent_version = agent_version
        self.tls_pins_sha256 = tls_pins_sha256
        self.env = env
        self.refresh_callback = refresh_callback
        self._client: Optional[httpx.AsyncClient] = None

    def _create_ssl_context(self) -> ssl.SSLContext:
        """Create an SSL context with hostname verification and certificate-chain validation.

        Retains full TLS verification: hostname is checked against the certificate,
        and the certificate chain is validated against system trust anchors.
        This context is bound to the actual TLS connection carried by httpx.
        """
        context = ssl.create_default_context()
        context.check_hostname = True
        context.verify_mode = ssl.CERT_REQUIRED
        return context

    async def __aenter__(self) -> "HTTPClient":
        ssl_context = self._create_ssl_context()
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(self.timeout),
            limits=httpx.Limits(max_connections=5, max_keepalive_connections=2),
            verify=ssl_context,
        )
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None

    def _get_headers(
        self,
        device_token: Optional[str] = None,
        extra_headers: Optional[Dict[str, str]] = None,
    ) -> Dict[str, str]:
        """Build request headers."""
        headers = {
            "User-Agent": f"OpenGuardKids-Agent/{self.agent_version}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        if device_token:
            headers["Authorization"] = f"Bearer {device_token}"
        if extra_headers:
            headers.update(extra_headers)
        return headers

    def _build_url(self, endpoint: str) -> str:
        """Build full URL from endpoint."""
        return urljoin(self.base_url + "/", endpoint.lstrip("/"))

    def set_refresh_callback(
        self,
        callback: Optional[Callable[..., Awaitable[Optional[str]]]],
    ) -> None:
        self.refresh_callback = callback

    async def _invoke_refresh_callback(self, failed_token: str) -> Optional[str]:
        callback = self.refresh_callback
        if callback is None:
            return None
        try:
            sig = inspect.signature(callback)
            accepts_arg = any(
                param.kind
                in (
                    inspect.Parameter.POSITIONAL_ONLY,
                    inspect.Parameter.POSITIONAL_OR_KEYWORD,
                    inspect.Parameter.VAR_POSITIONAL,
                )
                for param in sig.parameters.values()
            )
        except (TypeError, ValueError):
            accepts_arg = False
        if accepts_arg:
            return await callback(failed_token)
        return await callback()

    async def _request(
        self,
        method: str,
        endpoint: str,
        device_token: Optional[str] = None,
        json_data: Optional[Dict[str, Any]] = None,
        extra_headers: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """Make HTTP request with error handling."""
        if not self._client:
            raise RuntimeError("HTTPClient not initialized. Use async context manager.")

        url = self._build_url(endpoint)
        headers = self._get_headers(device_token, extra_headers)
        verify_tls_pinning(
            self.base_url,
            pins=self.tls_pins_sha256,
            env=self.env,
        )

        logger.debug("HTTP %s %s", method, url)

        try:
            response = await self._client.request(
                method=method,
                url=url,
                headers=headers,
                json=json_data,
            )
        except httpx.TimeoutException as e:
            logger.warning("Request timeout: %s %s", method, url)
            raise AgentTimeoutError(f"Request timed out after {self.timeout}s") from e
        except httpx.ConnectError as e:
            logger.warning("Connection error: %s %s", method, url)
            raise AgentConnectionError(f"Failed to connect to backend: {e}") from e
        except httpx.RequestError as e:
            logger.warning("Request error: %s %s - %s", method, url, e)
            raise AgentHTTPError(f"Request failed: {e}") from e

        # Log response status (without sensitive data)
        logger.debug("HTTP %s %s -> %d", method, url, response.status_code)

        refresh_attempts = 0
        if (
            response.status_code == 401
            and device_token
            and endpoint != "/pairing/refresh"
            and self.refresh_callback is not None
            and refresh_attempts < MAX_TOKEN_REFRESH_RETRIES
        ):
            try:
                refreshed_token = await self._invoke_refresh_callback(device_token)
            except Exception as error:
                logger.warning("Device token refresh failed: %s", error)
                refreshed_token = None
            if refreshed_token:
                refresh_attempts += 1
                headers = self._get_headers(refreshed_token, extra_headers)
                response = await self._client.request(
                    method=method,
                    url=url,
                    headers=headers,
                    json=json_data,
                )
                logger.debug("HTTP retry %s %s -> %d", method, url, response.status_code)

        # Parse response
        try:
            response_data = response.json() if response.content else {}
        except json.JSONDecodeError:
            response_data = {"raw": response.text}

        # Handle error responses
        if response.status_code >= 400:
            detail = response_data.get("detail", "Unknown error")
            if isinstance(detail, list):
                detail = "; ".join(str(d) for d in detail)

            error_msg = f"API error {response.status_code}: {detail}"
            logger.warning("API error: %s %s -> %s", method, url, error_msg)

            if response.status_code == 401:
                raise AgentAPIError(error_msg, status_code=401, response_data=response_data)
            elif response.status_code == 403:
                raise AgentAPIError(error_msg, status_code=403, response_data=response_data)
            elif response.status_code == 404:
                raise AgentAPIError(error_msg, status_code=404, response_data=response_data)
            elif response.status_code == 410:
                raise AgentAPIError(error_msg, status_code=410, response_data=response_data)
            elif response.status_code == 422:
                raise AgentAPIError(error_msg, status_code=422, response_data=response_data)
            else:
                raise AgentAPIError(error_msg, status_code=response.status_code, response_data=response_data)

        return response_data

    async def get(
        self,
        endpoint: str,
        device_token: Optional[str] = None,
        extra_headers: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """Make GET request."""
        return await self._request("GET", endpoint, device_token, None, extra_headers)

    async def post(
        self,
        endpoint: str,
        json_data: Dict[str, Any],
        device_token: Optional[str] = None,
        extra_headers: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """Make POST request."""
        return await self._request("POST", endpoint, device_token, json_data, extra_headers)

    async def patch(
        self,
        endpoint: str,
        json_data: Dict[str, Any],
        device_token: Optional[str] = None,
        extra_headers: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """Make PATCH request."""
        return await self._request("PATCH", endpoint, device_token, json_data, extra_headers)

    async def delete(
        self,
        endpoint: str,
        device_token: Optional[str] = None,
        extra_headers: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """Make DELETE request."""
        return await self._request("DELETE", endpoint, device_token, None, extra_headers)