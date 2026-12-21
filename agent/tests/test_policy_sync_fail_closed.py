"""Fail-closed Ed25519 production enforcement (Phase 5.5).

Production must require a valid Ed25519 key and must never accept checksum-only
or HMAC verification. Checksum-only is available only in development when an
explicit opt-in flag is set. Failed verification must not replace the active policy.
"""

import base64
import hashlib
from unittest.mock import AsyncMock

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from agent.config import AgentConfig
from agent.core.activity import ActivitySample
from agent.core.crypto import canonicalize_policy_for_verification
from agent.core.http_client import HTTPClient
from agent.service.agent_service import AgentService
from agent.service.policy_sync import verify_and_parse_agent_policy
from agent.storage.event_store import EventStore


def _keypair():
    private_key = Ed25519PrivateKey.generate()
    public_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("utf-8")
    return private_key, public_pem


def _policy(**overrides):
    data = {
        "id": "pol-1",
        "child_id": "child-1",
        "name": "Fail-closed Policy",
        "version": 1,
        "weekday_limit_min": 90,
        "weekend_limit_min": 150,
        "group_limits": {"study_unlimited": True, "study_min": 0, "games_min": 60, "entertainment_min": 30},
        "schedule_matrix": [[1] * 48 for _ in range(7)],
        "app_rules": [],
        "blocked_web_categories": ["adult"],
        "blocked_domains": ["a.com", "b.com"],
        "allowed_domains": ["c.com"],
        "safe_search_enabled": True,
    }
    data.update(overrides)
    return data


def _sign(private_key, policy_data):
    canonical = canonicalize_policy_for_verification(policy_data)
    checksum = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    signature = base64.b64encode(private_key.sign(canonical.encode("utf-8"))).decode("ascii")
    return checksum, signature


def _response(policy_data, *, checksum, signature, algorithm, key_id="key-v1"):
    return {
        "policy": policy_data,
        "policy_version": policy_data.get("version", 1),
        "checksum": checksum,
        "signature": signature,
        "signature_algorithm": algorithm,
        "key_id": key_id,
    }


def _signed_response(private_key, policy_data, key_id="key-v1"):
    checksum, signature = _sign(private_key, policy_data)
    return _response(
        policy_data,
        checksum=checksum,
        signature=signature,
        algorithm="Ed25519",
        key_id=key_id,
    )


def _checksum_only_response(policy_data):
    canonical = canonicalize_policy_for_verification(policy_data)
    checksum = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return _response(
        policy_data,
        checksum=checksum,
        signature=None,
        algorithm=None,
        key_id=None,
    )


def _config(*, env="production", public_key_pem=None, key_id="key-v1", allow_checksum_only_dev=False):
    return AgentConfig(
        backend_base_url="http://localhost:8000",
        agent_version="0.1.0",
        http_timeout_seconds=5.0,
        pairing_code=None,
        child_id="child-1",
        device_name="Test Device",
        log_level="INFO",
        ed25519_public_key_pem=public_key_pem,
        ed25519_key_id=key_id,
        env=env,
        allow_checksum_only_dev=allow_checksum_only_dev,
    )


def test_production_missing_key_rejects_checksum_only():
    result = verify_and_parse_agent_policy(
        _checksum_only_response(_policy()),
        _config(),
    )

    assert result.success is False
    assert result.policy is None
    assert "production requires" in (result.error or "").lower()
    assert "ed25519" in (result.error or "").lower()


def test_production_invalid_key_rejects():
    private_key, _ = _keypair()
    response = _signed_response(private_key, _policy())

    result = verify_and_parse_agent_policy(
        response,
        _config(public_key_pem="not-a-pem"),
    )

    assert result.success is False
    assert result.policy is None
    assert "public key" in (result.error or "").lower()


def test_production_checksum_only_policy_rejects_even_with_key():
    _, public_pem = _keypair()
    response = _checksum_only_response(_policy())

    result = verify_and_parse_agent_policy(
        response,
        _config(public_key_pem=public_pem),
    )

    assert result.success is False
    assert "signature" in (result.error or "").lower()


def test_production_hmac_signature_rejects():
    _, public_pem = _keypair()
    policy_data = _policy()
    canonical = canonicalize_policy_for_verification(policy_data)
    checksum = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    response = _response(
        policy_data,
        checksum=checksum,
        signature="not-a-real-hmac",
        algorithm="HMAC-SHA256",
    )

    result = verify_and_parse_agent_policy(
        response,
        _config(public_key_pem=public_pem),
    )

    assert result.success is False
    assert "hmac" in (result.error or "").lower()


def test_production_valid_ed25519_accepted():
    private_key, public_pem = _keypair()
    response = _signed_response(private_key, _policy())

    result = verify_and_parse_agent_policy(
        response,
        _config(public_key_pem=public_pem),
    )

    assert result.success is True
    assert result.signature_verified is True
    assert result.policy.blocked_domains == ("a.com", "b.com")
    assert result.policy.allowed_domains == ("c.com",)


def test_development_explicit_checksum_only_accepted():
    response = _checksum_only_response(_policy())

    result = verify_and_parse_agent_policy(
        response,
        _config(env="development", allow_checksum_only_dev=True),
    )

    assert result.success is True
    assert result.signature_verified is False
    assert result.policy.blocked_domains == ("a.com", "b.com")


def test_development_without_fallback_permission_rejects():
    response = _checksum_only_response(_policy())

    result = verify_and_parse_agent_policy(
        response,
        _config(env="development", allow_checksum_only_dev=False),
    )

    assert result.success is False
    assert "development requires" in (result.error or "").lower()


def test_development_invalid_key_rejects_even_with_fallback():
    private_key, _ = _keypair()
    response = _signed_response(private_key, _policy())

    result = verify_and_parse_agent_policy(
        response,
        _config(
            env="development",
            public_key_pem="not-a-pem",
            allow_checksum_only_dev=True,
        ),
    )

    assert result.success is False
    assert "public key" in (result.error or "").lower()


def test_production_with_fallback_flag_and_no_key_rejects():
    response = _checksum_only_response(_policy())

    result = verify_and_parse_agent_policy(
        response,
        _config(env="production", allow_checksum_only_dev=True),
    )

    assert result.success is False
    assert "disabled in production" in (result.error or "").lower()


@pytest.mark.parametrize(
    "field,value",
    [
        ("blocked_domains", ["a.com", "evil.com"]),
        ("allowed_domains", ["c.com", "evil.com"]),
    ],
)
def test_production_rejects_tampered_domain_fields(field, value):
    private_key, public_pem = _keypair()
    response = _signed_response(private_key, _policy())
    response["policy"][field] = value  # Tampered after signing/checksum

    result = verify_and_parse_agent_policy(
        response,
        _config(public_key_pem=public_pem),
    )

    assert result.success is False
    assert result.policy is None


class _FakeClient(HTTPClient):
    def __init__(self, get_mock):
        super().__init__(base_url="http://localhost:8000", timeout=5.0, agent_version="0.1.0")
        self._get_mock = get_mock
        self._post_mock = AsyncMock()

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        return None

    async def get(self, endpoint, device_token=None, extra_headers=None):
        return await self._get_mock(endpoint, device_token=device_token)

    async def post(self, endpoint, json_data, device_token=None, extra_headers=None):
        return await self._post_mock(endpoint, json_data=json_data, device_token=device_token)


@pytest.mark.asyncio
async def test_failed_verification_preserves_old_active_policy(tmp_path):
    private_key, public_pem = _keypair()
    old_policy = _policy(version=1, id="pol-1")
    old_response = _signed_response(private_key, old_policy)

    new_response = _signed_response(private_key, _policy(version=2, id="pol-2"))
    new_response["policy"]["allowed_domains"] = ["c.com", "evil.com"]  # Tamper after signing

    get_mock = AsyncMock(side_effect=[old_response, new_response])
    client = _FakeClient(get_mock)
    config = _config(public_key_pem=public_pem)
    store = EventStore(str(tmp_path / "agent.sqlite3"), device_id="dev-1", child_id="child-1")

    class _Source:
        def sample(self):
            return ActivitySample("active", "chrome.exe", 5)

    service = AgentService(
        store=store,
        activity_source=_Source(),
        config=config,
        http_client=client,
        device_token_provider=lambda: "device-token",
    )

    try:
        first = await service.sync_policy_from_backend()
        assert first.success is True
        assert service.policy is not None
        assert service.policy.policy_id == "pol-1"
        assert service.policy.version == 1

        second = await service.sync_policy_from_backend()
        assert second.success is False
        assert service.policy is not None
        assert service.policy.policy_id == "pol-1"
        assert service.policy.version == 1

        record = store.load_policy_record()
        assert record["policy_version"] == 1
    finally:
        store.close()