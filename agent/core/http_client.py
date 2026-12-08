"""HTTP client for agent-backend communication."""

import json
from typing import Any, Dict, Optional
from urllib.parse import urljoin

import httpx

from agent.core.logging import get_logger

logger = get_logger("http_client")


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


class HTTPClient:
    """HTTP client with timeout, error handling, and sensitive data protection."""

    def __init__(
        self,
        base_url: str,
        timeout: float = 10.0,
        agent_version: str = "0.1.0",
    ):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.agent_version = agent_version
        self._client: Optional[httpx.AsyncClient] = None

    async def __aenter__(self) -> "HTTPClient":
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(self.timeout),
            limits=httpx.Limits(max_connections=5, max_keepalive_connections=2),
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