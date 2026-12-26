"""Async unit tests for Backend Heartbeat & Policy Sync integration."""

import base64
from datetime import datetime, timezone
from unittest.mock import AsyncMock

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519

from agent.config import AgentConfig
from agent.core.activity import ActivitySample
from agent.core.crypto import canonicalize_policy_for_verification, sha256_checksum
from agent.core.http_client import AgentConnectionError, HTTPClient
from agent.service.agent_service import AgentService
from agent.service.heartbeat import build_heartbeat_payload, send_heartbeat
from agent.service.policy_sync import fetch_active_policy, verify_and_parse_agent_policy
from agent.storage.event_store import EventStore


def _make_config(public_key_pem=None, key_id=None) -> AgentConfig:
    return AgentConfig(
        backend_base_url="http://localhost:8000",
        agent_version="0.1.0",
        http_timeout_seconds=5.0,
        pairing_code=None,
        child_id="child_001",
        device_name="PC-Child",
        log_level="INFO",
        ed25519_public_key_pem=public_key_pem,
        ed25519_key_id=key_id,
    )


def _generate_ed25519_pair():
    private_key = ed25519.Ed25519PrivateKey.generate()
    public_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("utf-8")
    return private_key, public_pem


def _make_signed_policy_response(private_key=None, version=2, key_id="v1"):
    policy_data = {
        "id": "pol_123",
        "child_id": "child_001",
        "name": "School Policy",
        "version": version,
        "is_active": True,
        "weekday_limit_min": 90,
        "weekend_limit_min": 150,
        "group_limits": {
            "study_unlimited": True,
            "study_min": 120,
            "games_min": 30,
            "entertainment_min": 60,
        },
        "schedule_matrix": [[1] * 48 for _ in range(7)],
        "app_rules": [],
        "blocked_web_categories": ["adult"],
        "safe_search_enabled": True,
        "created_by_parent_id": "parent_001",
        "created_at": "2026-12-08T10:00:00Z",
    }
    canonical = canonicalize_policy_for_verification(policy_data)
    checksum = sha256_checksum(canonical)
    if private_key is not None:
        signature = base64.b64encode(private_key.sign(canonical.encode("utf-8"))).decode("ascii")
        algo = "Ed25519"
    else:
        signature = "dev-hmac-placeholder"
        algo = "HMAC-SHA256"

    return {
        "policy": policy_data,
        "policy_version": version,
        "checksum": checksum,
        "signature": signature,
        "signature_algorithm": algo,
        "key_id": key_id,
    }


class _FakeAsyncHTTPClient(HTTPClient):
    """Minimal HTTPClient stub implementing async context manager without network I/O."""

    def __init__(self, *, post_mock=None, get_mock=None):
        super().__init__(base_url="http://localhost:8000", timeout=5.0, agent_version="0.1.0")
        self._post_mock = post_mock or AsyncMock()
        self._get_mock = get_mock or AsyncMock()

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        return None

    async def post(self, endpoint, json_data, device_token=None, extra_headers=None):
        return await self._post_mock(endpoint, json_data=json_data, device_token=device_token)

    async def get(self, endpoint, device_token=None, extra_headers=None):
        return await self._get_mock(endpoint, device_token=device_token)


def test_heartbeat_payload_contains_only_allowed_backend_fields():
    allowed_fields = {
        "is_locked",
        "lock_message",
        "paused_until",
        "used_today_min",
        "policy_version",
        "agent_version",
        "os_version",
        "ip_address",
        "data_wipe_completed_at",
    }
    payload = build_heartbeat_payload(
        policy_version=3,
        used_today_min=45,
        is_locked=False,
        agent_version="0.1.0",
    )
    assert set(payload.keys()).issubset(allowed_fields)
    assert payload["policy_version"] == 3
    assert payload["used_today_min"] == 45
    assert payload["is_locked"] is False


@pytest.mark.asyncio
async def test_send_heartbeat_success():
    post_mock = AsyncMock(
        return_value={
            "policy_version": 2,
            "policy_updated": True,
            "commands": [{"command": "lock", "message": "Bedtime"}],
            "server_time": "2026-12-17T09:00:00Z",
        }
    )
    client = _FakeAsyncHTTPClient(post_mock=post_mock)

    result = await send_heartbeat(
        client,
        "secret-device-token",
        policy_version=1,
        used_today_min=30,
    )

    assert result.success is True
    assert result.policy_version == 2
    assert result.policy_updated is True
    assert len(result.commands) == 1
    post_mock.assert_awaited_once()
    args, kwargs = post_mock.call_args
    assert args[0] == "/heartbeat"
    assert kwargs["device_token"] == "secret-device-token"


@pytest.mark.asyncio
async def test_send_heartbeat_reports_local_data_wipe_completion(tmp_path):
    post_mock = AsyncMock(
        return_value={
            "policy_version": 1,
            "policy_updated": False,
            "commands": [],
            "server_time": "2026-12-26T12:00:00Z",
            "pending_data_wipe_at": None,
        }
    )
    client = _FakeAsyncHTTPClient(post_mock=post_mock)
    completed_at = datetime(2026, 12, 26, 12, 1, 0, tzinfo=timezone.utc)

    result = await send_heartbeat(
        client,
        "secret-device-token",
        policy_version=1,
        data_wipe_completed_at=completed_at,
    )

    assert result.success is True
    assert result.pending_data_wipe_at is None
    sent_payload = post_mock.await_args.kwargs["json_data"]
    assert sent_payload["data_wipe_completed_at"] == completed_at.isoformat()


@pytest.mark.asyncio
async def test_send_heartbeat_handles_connection_error():
    post_mock = AsyncMock(side_effect=AgentConnectionError("backend offline"))
    client = _FakeAsyncHTTPClient(post_mock=post_mock)

    result = await send_heartbeat(client, "token-123", policy_version=1)

    assert result.success is False
    assert result.status_code == 503


def test_policy_sync_verifies_ed25519_signature():
    private_key, public_pem = _generate_ed25519_pair()
    response = _make_signed_policy_response(private_key=private_key, version=5, key_id="v1")
    config = _make_config(public_key_pem=public_pem, key_id="v1")

    result = verify_and_parse_agent_policy(response, config)

    assert result.success is True
    assert result.signature_verified is True
    assert result.policy_version == 5
    assert result.policy.policy_id == "pol_123"
    assert result.policy.weekday_quota_minutes == 90


def test_policy_sync_rejects_tampered_signed_policy():
    private_key, public_pem = _generate_ed25519_pair()
    response = _make_signed_policy_response(private_key=private_key, version=2, key_id="v1")
    response["policy"]["weekday_limit_min"] = 999  # Tamper after checksum/signing
    config = _make_config(public_key_pem=public_pem, key_id="v1")

    result = verify_and_parse_agent_policy(response, config)

    assert result.success is False
    assert "checksum" in (result.error or "").lower() or "signature" in (result.error or "").lower()


@pytest.mark.asyncio
async def test_fetch_active_policy_downloads_and_caches_in_agent_service(tmp_path):
    private_key, public_pem = _generate_ed25519_pair()
    signed_policy = _make_signed_policy_response(private_key=private_key, version=2, key_id="v1")

    post_mock = AsyncMock(
        return_value={
            "policy_version": 2,
            "policy_updated": True,
            "commands": [],
            "server_time": "2026-12-17T09:00:00Z",
        }
    )
    get_mock = AsyncMock(return_value=signed_policy)
    client = _FakeAsyncHTTPClient(post_mock=post_mock, get_mock=get_mock)
    config = _make_config(public_key_pem=public_pem, key_id="v1")
    store = EventStore(str(tmp_path / "agent.sqlite3"), device_id="dev_1", child_id="child_001")

    class _SingleSampleSource:
        def sample(self):
            return ActivitySample("active", "chrome.exe", 5)

    service = AgentService(
        store=store,
        activity_source=_SingleSampleSource(),
        config=config,
        http_client=client,
        device_token_provider=lambda: "dev-token-abc",
    )

    try:
        now = datetime(2026, 12, 17, 9, 0, tzinfo=timezone.utc)
        sample = await service.run_cycle(now=now, force_sync=True)

        assert sample.app_name == "chrome.exe"
        assert service.policy is not None
        assert service.policy.policy_id == "pol_123"
        assert service.policy.version == 2
        record = store.load_policy_record()
        assert record["policy_version"] == 2
        assert record["integrity"]["signature_verified"] is True
        rows = store.connection.execute("SELECT event_type FROM events").fetchall()
        event_types = [r["event_type"] for r in rows]
        assert "policy_synced" in event_types
    finally:
        store.close()
