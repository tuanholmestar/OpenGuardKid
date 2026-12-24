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
from agent.core.dns_proxy import DNSPolicyFilter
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


def test_policy_anti_replay_rejects_older_version_and_allows_equal_or_newer():
    private_key, public_pem = _keypair()
    cfg = _config(public_key_pem=public_pem)

    older = _signed_response(private_key, _policy(version=2))
    same = _signed_response(private_key, _policy(version=3))
    newer = _signed_response(private_key, _policy(version=4))

    res_older = verify_and_parse_agent_policy(older, cfg, current_policy_version=3)
    assert res_older.success is False
    assert res_older.policy is None
    assert "replay" in (res_older.error or "").lower()

    res_same = verify_and_parse_agent_policy(same, cfg, current_policy_version=3)
    assert res_same.success is True
    assert res_same.policy_version == 3

    res_newer = verify_and_parse_agent_policy(newer, cfg, current_policy_version=3)
    assert res_newer.success is True
    assert res_newer.policy_version == 4


def test_policy_anti_replay_rejects_tampered_outer_envelope_version():
    private_key, public_pem = _keypair()
    cfg = _config(public_key_pem=public_pem)

    # Attacker wraps validly-signed v1 policy with fake outer policy_version=99
    replayed = _signed_response(private_key, _policy(version=1))
    replayed["policy_version"] = 99

    result = verify_and_parse_agent_policy(replayed, cfg, current_policy_version=2)
    assert result.success is False
    assert "mismatch" in (result.error or "").lower()


def test_cross_child_policy_binding_rejects_mismatched_child_id():
    private_key, public_pem = _keypair()
    cfg = _config(public_key_pem=public_pem)

    other_child_policy = _signed_response(private_key, _policy(version=2, child_id="child-other"))
    result = verify_and_parse_agent_policy(
        other_child_policy,
        cfg,
        expected_child_id="child-1",
    )
    assert result.success is False
    assert result.policy is None
    assert "cross-child" in (result.error or "").lower()

    # Matching child_id is accepted
    own_child_policy = _signed_response(private_key, _policy(version=2, child_id="child-1"))
    ok_res = verify_and_parse_agent_policy(
        own_child_policy,
        cfg,
        expected_child_id="child-1",
    )
    assert ok_res.success is True


@pytest.mark.asyncio
async def test_agent_service_rejects_replay_and_cross_child_and_flushes_dns_on_update(tmp_path):
    private_key, public_pem = _keypair()
    v2_ok = _signed_response(private_key, _policy(version=2, id="pol-v2", child_id="child-1"))
    v3_ok = _signed_response(
        private_key,
        _policy(version=3, id="pol-v3", child_id="child-1", blocked_domains=["bad.example"]),
    )
    v2_replay = _signed_response(private_key, _policy(version=2, id="pol-v2", child_id="child-1"))
    v4_wrong_child = _signed_response(
        private_key,
        _policy(version=4, id="pol-v4", child_id="child-2"),
    )

    get_mock = AsyncMock(side_effect=[v2_ok, v3_ok, v2_replay, v4_wrong_child])
    client = _FakeClient(get_mock)
    config = _config(public_key_pem=public_pem)
    store = EventStore(str(tmp_path / "agent.sqlite3"), device_id="dev-1", child_id="child-1")
    dns_filter = DNSPolicyFilter()
    flush_calls = []

    class _Source:
        def sample(self):
            return ActivitySample("active", "chrome.exe", 5)

    service = AgentService(
        store=store,
        activity_source=_Source(),
        config=config,
        http_client=client,
        device_token_provider=lambda: "device-token",
        dns_filter=dns_filter,
        dns_cache_flusher=lambda: (flush_calls.append(1) or True),
    )

    try:
        r1 = await service.sync_policy_from_backend()
        assert r1.success is True
        assert service.policy.version == 2
        assert len(flush_calls) == 1

        r2 = await service.sync_policy_from_backend()
        assert r2.success is True
        assert service.policy.version == 3
        assert dns_filter.evaluate("bad.example").action == "block"
        assert len(flush_calls) == 2

        # Replay of validly-signed v2 must be rejected; v3 preserved; DNS flush NOT called
        r3 = await service.sync_policy_from_backend()
        assert r3.success is False
        assert "replay" in (r3.error or "").lower()
        assert service.policy.version == 3
        assert store.load_policy_record()["policy_version"] == 3
        assert len(flush_calls) == 2

        # Validly-signed v4 for another child must be rejected; v3 preserved; DNS flush NOT called
        r4 = await service.sync_policy_from_backend()
        assert r4.success is False
        assert "cross-child" in (r4.error or "").lower()
        assert service.policy.version == 3
        assert store.load_policy_record()["policy_version"] == 3
        assert len(flush_calls) == 2
    finally:
        store.close()


def test_same_version_equivocation_rejected_while_identical_checksum_is_idempotent():
    private_key, public_pem = _keypair()
    cfg = _config(public_key_pem=public_pem)

    active_v3 = _signed_response(
        private_key,
        _policy(version=3, weekday_limit_min=90, blocked_domains=["a.com"]),
    )
    identical_v3 = _signed_response(
        private_key,
        _policy(version=3, weekday_limit_min=90, blocked_domains=["a.com"]),
    )
    # Different content signed validly under the SAME policy_version=3
    equivocated_v3 = _signed_response(
        private_key,
        _policy(version=3, weekday_limit_min=600, blocked_domains=[]),
    )

    first = verify_and_parse_agent_policy(active_v3, cfg)
    assert first.success is True

    # Identical version + identical checksum -> allowed (idempotent)
    same_ok = verify_and_parse_agent_policy(
        identical_v3,
        cfg,
        current_policy_version=3,
        current_policy_checksum=first.integrity["checksum"],
    )
    assert same_ok.success is True
    assert same_ok.policy_version == 3

    # Same version + different checksum -> REJECTED!
    swapped = verify_and_parse_agent_policy(
        equivocated_v3,
        cfg,
        current_policy_version=3,
        current_policy_checksum=first.integrity["checksum"],
    )
    assert swapped.success is False
    assert swapped.policy is None
    assert "equivocation" in (swapped.error or "").lower()
    assert "checksum differs" in (swapped.error or "").lower()


@pytest.mark.asyncio
async def test_reboot_persists_policy_version_reverifies_cache_and_rejects_equivocation(tmp_path):
    private_key, public_pem = _keypair()
    cfg = _config(public_key_pem=public_pem)
    db_file = str(tmp_path / "agent.sqlite3")

    v3_original = _signed_response(
        private_key,
        _policy(version=3, id="pol-v3", weekday_limit_min=90, blocked_domains=["blocked.example"]),
    )
    v3_identical = _signed_response(
        private_key,
        _policy(version=3, id="pol-v3", weekday_limit_min=90, blocked_domains=["blocked.example"]),
    )
    v3_swapped = _signed_response(
        private_key,
        _policy(version=3, id="pol-v3-swap", weekday_limit_min=999, blocked_domains=[]),
    )
    v2_replay = _signed_response(
        private_key,
        _policy(version=2, id="pol-v2", weekday_limit_min=300),
    )

    class _Source:
        def sample(self):
            return ActivitySample("active", "chrome.exe", 5)

    # Boot 1: download and persist signed policy v3
    store1 = EventStore(db_file, device_id="dev-1", child_id="child-1")
    try:
        svc1 = AgentService(
            store=store1,
            activity_source=_Source(),
            config=cfg,
            http_client=_FakeClient(AsyncMock(side_effect=[v3_original])),
            device_token_provider=lambda: "device-token",
        )
        res1 = await svc1.sync_policy_from_backend()
        assert res1.success is True
        assert svc1.policy is not None
        assert svc1.policy.version == 3
    finally:
        store1.close()

    # Boot 2 (simulated reboot): loads and cryptographically re-verifies cached v3 from SQLite
    store2 = EventStore(db_file, device_id="dev-1", child_id="child-1")
    try:
        svc2 = AgentService(
            store=store2,
            activity_source=_Source(),
            config=cfg,
            http_client=_FakeClient(AsyncMock(side_effect=[v3_identical, v3_swapped, v2_replay])),
            device_token_provider=lambda: "device-token",
        )
        assert svc2.policy is not None
        assert svc2.policy.version == 3
        assert svc2._current_policy_version() == 3
        assert svc2.policy.blocked_domains == ("blocked.example",)

        # Idempotent re-fetch of identical v3 succeeds
        idem = await svc2.sync_policy_from_backend()
        assert idem.success is True

        # Equivocated v3 (different content, same version 3) is rejected after reboot
        equiv = await svc2.sync_policy_from_backend()
        assert equiv.success is False
        assert "equivocation" in (equiv.error or "").lower()
        assert svc2.policy.weekday_quota_minutes == 90

        # Replay of older v2 is also rejected after reboot
        replay = await svc2.sync_policy_from_backend()
        assert replay.success is False
        assert "replay" in (replay.error or "").lower()
        assert svc2.policy.version == 3
    finally:
        store2.close()


@pytest.mark.asyncio
async def test_tampered_cached_policy_on_disk_fails_closed_logs_event_and_keeps_version(tmp_path):
    import json

    private_key, public_pem = _keypair()
    cfg = _config(public_key_pem=public_pem)
    db_file = str(tmp_path / "agent.sqlite3")

    v3_original = _signed_response(
        private_key,
        _policy(version=3, id="pol-v3", weekday_limit_min=90, blocked_domains=["blocked.example"]),
    )
    v2_replay = _signed_response(
        private_key,
        _policy(version=2, id="pol-v2", weekday_limit_min=400),
    )
    v3_recovery = _signed_response(
        private_key,
        _policy(version=3, id="pol-v3", weekday_limit_min=90, blocked_domains=["blocked.example"]),
    )

    class _Source:
        def sample(self):
            return ActivitySample("active", "chrome.exe", 5)

    # 1. Sync valid v3 to SQLite cache
    store1 = EventStore(db_file, device_id="dev-1", child_id="child-1")
    try:
        svc1 = AgentService(
            store=store1,
            activity_source=_Source(),
            config=cfg,
            http_client=_FakeClient(AsyncMock(side_effect=[v3_original])),
            device_token_provider=lambda: "device-token",
        )
        assert (await svc1.sync_policy_from_backend()).success is True
    finally:
        store1.close()

    # 2. Simulate offline SQLite tampering of policy_json on disk
    store_tamper = EventStore(db_file, device_id="dev-1", child_id="child-1")
    try:
        row = store_tamper.connection.execute(
            "SELECT policy_json FROM active_policy WHERE singleton_id = 1"
        ).fetchone()
        forged = json.loads(row["policy_json"])
        forged["weekday_limit_min"] = 999
        forged["blocked_domains"] = []
        with store_tamper.connection:
            store_tamper.connection.execute(
                "UPDATE active_policy SET policy_json = ? WHERE singleton_id = 1",
                (json.dumps(forged),),
            )
    finally:
        store_tamper.close()

    # 3. Restart AgentService in production -> refuses tampered cache, logs cached_policy_tampered,
    # preserves persisted policy_version=3 against v2 replay, and recovers when genuine v3 arrives!
    store2 = EventStore(db_file, device_id="dev-1", child_id="child-1")
    try:
        svc2 = AgentService(
            store=store2,
            activity_source=_Source(),
            config=cfg,
            http_client=_FakeClient(AsyncMock(side_effect=[v2_replay, v3_recovery])),
            device_token_provider=lambda: "device-token",
        )
        assert svc2.policy is None
        assert svc2._current_policy_version() == 3
        events = [e["type"] for e in store2.pending_events()]
        assert "cached_policy_tampered" in events

        # Network replay of v2 is still rejected even though self.policy is None
        rep = await svc2.sync_policy_from_backend()
        assert rep.success is False
        assert "replay" in (rep.error or "").lower()
        assert svc2.policy is None

        # Genuine signed v3 from Backend heals the cache
        healed = await svc2.sync_policy_from_backend()
        assert healed.success is True
        assert svc2.policy is not None
        assert svc2.policy.version == 3
        assert svc2.policy.weekday_quota_minutes == 90

        # Also test stripping integrity_json to '{}' on disk -> must fail closed in production!
        with store2.connection:
            store2.connection.execute(
                "UPDATE active_policy SET integrity_json = '{}' WHERE singleton_id = 1"
            )
        svc3 = AgentService(
            store=store2,
            activity_source=_Source(),
            config=cfg,
            http_client=_FakeClient(AsyncMock()),
            device_token_provider=lambda: "device-token",
        )
        assert svc3.policy is None
    finally:
        store2.close()
