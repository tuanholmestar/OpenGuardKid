"""Focused agent Ed25519 rejection tests: unknown key ID, unsupported algorithm, wrong key.

These verify the agent refuses policies signed/labeled inconsistently before
accepting, caching, or applying them.
"""

import base64
import hashlib

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from agent.config import AgentConfig
from agent.core.crypto import canonicalize_policy_for_verification
from agent.service.policy_sync import verify_and_parse_agent_policy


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
        "name": "Enhanced Rejection Policy",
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


def _signed(private_key, policy_data):
    canonical = canonicalize_policy_for_verification(policy_data)
    checksum = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    signature = base64.b64encode(private_key.sign(canonical.encode("utf-8"))).decode("ascii")
    return checksum, signature


def _response(policy_data, *, checksum, signature, algorithm, key_id):
    return {
        "policy": policy_data,
        "policy_version": policy_data.get("version", 1),
        "checksum": checksum,
        "signature": signature,
        "signature_algorithm": algorithm,
        "key_id": key_id,
    }


def _config(*, env="production", public_key_pem=None, key_id="key-v1"):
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
        allow_checksum_only_dev=False,
    )


def test_production_rejects_unknown_key_id():
    private_key, public_pem = _keypair()
    policy_data = _policy()
    checksum, signature = _signed(private_key, policy_data)

    # Signature is valid but labeled with a key id the agent does not trust.
    response = _response(policy_data, checksum=checksum, signature=signature, algorithm="Ed25519", key_id="attacker-key")
    result = verify_and_parse_agent_policy(response, _config(public_key_pem=public_pem, key_id="key-v1"))

    assert result.success is False
    assert result.policy is None
    assert "key id" in (result.error or "").lower()


def test_production_rejects_unsupported_algorithm():
    private_key, public_pem = _keypair()
    policy_data = _policy()
    checksum, signature = _signed(private_key, policy_data)

    response = _response(policy_data, checksum=checksum, signature=signature, algorithm="RSA-PSS", key_id="key-v1")
    result = verify_and_parse_agent_policy(response, _config(public_key_pem=public_pem, key_id="key-v1"))

    assert result.success is False
    assert result.policy is None
    assert "unknown signature algorithm" in (result.error or "").lower()


def test_production_rejects_signature_signed_by_wrong_key():
    signing_key, _ = _keypair()  # key the response is signed with
    trust_key, public_pem = _keypair()  # key the agent trusts (different)
    policy_data = _policy()
    checksum, signature = _signed(signing_key, policy_data)

    response = _response(policy_data, checksum=checksum, signature=signature, algorithm="Ed25519", key_id="key-v1")
    result = verify_and_parse_agent_policy(response, _config(public_key_pem=public_pem, key_id="key-v1"))

    assert result.success is False
    assert result.policy is None
    assert "signature" in (result.error or "").lower()


def test_production_accepts_valid_signature_matching_trusted_key():
    trusted_key, public_pem = _keypair()
    policy_data = _policy()
    checksum, signature = _signed(trusted_key, policy_data)

    response = _response(policy_data, checksum=checksum, signature=signature, algorithm="Ed25519", key_id="key-v1")
    result = verify_and_parse_agent_policy(response, _config(public_key_pem=public_pem, key_id="key-v1"))

    assert result.success is True
    assert result.signature_verified is True
    assert result.policy is not None


def test_backend_agent_canonicalization_parity():
    pytest.importorskip("sqlalchemy")
    from backend.app.services.policy_integrity import _canonicalize_policy

    policy_data = _policy()
    # Backend canonicalization expects a policy-like object exposing *_json fields.
    class _Stub:
        child_id = policy_data["child_id"]
        name = policy_data["name"]
        version = policy_data["version"]
        weekday_limit_min = policy_data["weekday_limit_min"]
        weekend_limit_min = policy_data["weekend_limit_min"]
        group_limits_json = policy_data["group_limits"]
        schedule_matrix_json = policy_data["schedule_matrix"]
        app_rules_json = policy_data["app_rules"]
        blocked_web_categories_json = policy_data["blocked_web_categories"]
        blocked_domains_json = policy_data["blocked_domains"]
        allowed_domains_json = policy_data["allowed_domains"]
        safe_search_enabled = policy_data["safe_search_enabled"]

    backend_canonical = _canonicalize_policy(_Stub())
    agent_canonical = canonicalize_policy_for_verification(policy_data)
    assert backend_canonical == agent_canonical