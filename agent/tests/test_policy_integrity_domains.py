"""Regression tests for policy integrity covering domain fields (Phase 5.3, Task D).

Verifies:
- The agent canonicalization includes blocked_domains/allowed_domains (always,
  defaulting to empty lists) and matches the backend canonicalizer exactly.
- A policy correctly signed with domains verifies; tampering domains after
  signing is rejected (checksum/signature mismatch).
- Production verification stays Ed25519 (not silently checksum-only).
"""

import base64
import hashlib
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from agent.core.crypto import (
    CryptoError,
    PolicyVerifier,
    canonicalize_policy_for_verification,
)


def _keypair():
    private_key = Ed25519PrivateKey.generate()
    public_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("utf-8")
    return private_key, public_pem


def _sign(private_key, policy_dict):
    canonical = canonicalize_policy_for_verification(policy_dict)
    checksum = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    signature = base64.b64encode(private_key.sign(canonical.encode("utf-8"))).decode("ascii")
    return checksum, signature


def _verify(public_pem, policy_dict, checksum, signature, key_id="key-v1"):
    verifier = PolicyVerifier(public_pem, expected_key_id=key_id)
    return verifier.verify_policy(
        policy_dict, checksum, signature, "Ed25519", key_id
    )


def _policy(**overrides):
    data = {
        "child_id": "child-1",
        "name": "Domain Policy",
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


def _policy_obj(data):
    # Minimal stand-in exposing the attribute names _canonicalize_policy reads.
    return SimpleNamespace(
        child_id=data["child_id"],
        name=data["name"],
        version=data["version"],
        weekday_limit_min=data["weekday_limit_min"],
        weekend_limit_min=data["weekend_limit_min"],
        group_limits_json=data["group_limits"],
        schedule_matrix_json=data["schedule_matrix"],
        app_rules_json=data["app_rules"],
        blocked_web_categories_json=data["blocked_web_categories"],
        blocked_domains_json=data["blocked_domains"],
        allowed_domains_json=data["allowed_domains"],
        safe_search_enabled=data["safe_search_enabled"],
    )


def _repo_root():
    return Path(__file__).resolve().parents[2]


def test_canonical_includes_domains_and_defaults_them_to_empty():
    with_domains = _policy()
    canonical = canonicalize_policy_for_verification(with_domains)
    assert "a.com" in canonical and "c.com" in canonical

    without = {k: v for k, v in with_domains.items() if k not in ("blocked_domains", "allowed_domains")}
    canonical_without = canonicalize_policy_for_verification(without)
    # Backend always includes the keys (default []), so the agent must too.
    assert '"blocked_domains":[]' in canonical_without
    assert '"allowed_domains":[]' in canonical_without
    assert canonical != canonical_without


def test_verify_accepts_correctly_signed_policy_with_domains():
    private_key, public_pem = _keypair()
    policy = _policy()
    checksum, signature = _sign(private_key, policy)
    assert _verify(public_pem, policy, checksum, signature) is True


def test_verify_rejects_domain_tampering_after_signing():
    private_key, public_pem = _keypair()
    policy = _policy()
    checksum, signature = _sign(private_key, policy)

    tampered = _policy(blocked_domains=["a.com", "evil.com"], allowed_domains=["c.com"])
    with pytest.raises(CryptoError):
        _verify(public_pem, tampered, checksum, signature)

    tampered_allowed = _policy(allowed_domains=["c.com", "evil-allow.com"])
    with pytest.raises(CryptoError):
        _verify(public_pem, tampered_allowed, checksum, signature)


def test_parity_agent_and_backend_canonical_with_domains():
    pytest.importorskip("sqlalchemy")
    sys.path.insert(0, str(_repo_root()))
    from backend.app.services.policy_integrity import _canonicalize_policy as backend_canonicalize

    data = _policy()
    assert canonicalize_policy_for_verification(data) == backend_canonicalize(_policy_obj(data))


def test_parity_agent_and_backend_canonical_empty_domains():
    pytest.importorskip("sqlalchemy")
    sys.path.insert(0, str(_repo_root()))
    from backend.app.services.policy_integrity import _canonicalize_policy as backend_canonicalize

    data = _policy(blocked_domains=[], allowed_domains=[])
    assert canonicalize_policy_for_verification(data) == backend_canonicalize(_policy_obj(data))


def test_production_verification_requires_ed25519_not_checksum_only():
    """A valid checksum but bad/unsigned Ed25519 signature must still be rejected."""
    private_key, public_pem = _keypair()
    policy = _policy()
    canonical = canonicalize_policy_for_verification(policy)
    checksum = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    # Correct checksum but a signature from a DIFFERENT key -> must reject.
    other_key, _ = _keypair()
    wrong_signature = base64.b64encode(other_key.sign(canonical.encode("utf-8"))).decode("ascii")
    with pytest.raises(CryptoError, match="signature verification failed"):
        _verify(public_pem, policy, checksum, wrong_signature)
