"""Regression tests for domain management on the Agent (ISSUE-05A).

Verifies that AgentPolicy parses/round-trips blocked_domains/allowed_domains and
that AgentService._apply_policy_to_dns_filter pushes them into DNSPolicyFilter,
preserving subdomain matching, whitelist precedence, and NT6 protection.
"""

import pytest

from agent.core.dns_proxy import DNSPolicyFilter
from agent.core.policy import AgentPolicy, parse_policy
from agent.service.agent_service import AgentService
from agent.storage.event_store import EventStore


def _policy_payload(**overrides):
    payload = {
        "id": "policy-domain-test",
        "child_id": "child-1",
        "name": "Domain Test Policy",
        "version": 1,
        "timezone": "Asia/Ho_Chi_Minh",
        "weekday_limit_min": 90,
        "weekend_limit_min": 150,
        "weekly_schedule": [[True] * 48 for _ in range(7)],
        "blocked_domains": ["blocked-demo.example", "blocked-demo-2.example"],
        "allowed_domains": ["example.org"],
        "blocked_web_categories": ["social"],
        "safe_search_enabled": True,
    }
    payload.update(overrides)
    return payload


def test_agent_policy_parses_and_roundtrips_domains():
    policy = parse_policy(_policy_payload())
    assert policy.blocked_domains == ("blocked-demo.example", "blocked-demo-2.example")
    assert policy.allowed_domains == ("example.org",)

    dumped = policy.to_dict()
    assert dumped["blocked_domains"] == ["blocked-demo.example", "blocked-demo-2.example"]
    assert dumped["allowed_domains"] == ["example.org"]

    # Round-trip through the dict
    again = parse_policy(dumped)
    assert again.blocked_domains == policy.blocked_domains
    assert again.allowed_domains == policy.allowed_domains


def test_agent_policy_defaults_domains_when_absent():
    payload = _policy_payload()
    payload.pop("blocked_domains")
    payload.pop("allowed_domains")
    policy = parse_policy(payload)
    assert policy.blocked_domains == ()
    assert policy.allowed_domains == ()


def test_apply_policy_to_dns_filter_applies_domains(tmp_path):
    store = EventStore(str(tmp_path / "agent.sqlite3"), device_id="dev-1", child_id="child-1")
    dns_filter = DNSPolicyFilter()
    service = AgentService(store=store, activity_source=None, dns_filter=dns_filter)
    try:
        service.policy = parse_policy(_policy_payload())
        service._apply_policy_to_dns_filter()

        # Subdomain of a blocked domain is blocked
        blocked = dns_filter.evaluate("sub.blocked-demo.example")
        assert blocked.action == "block"
        assert blocked.reason == "blocked_domain_rule"

        # Exact blocked domain is blocked
        assert dns_filter.evaluate("blocked-demo-2.example").action == "block"

        # Explicit allowlist wins over the blocked "social" category (whitelist precedence)
        allowed = dns_filter.evaluate("example.org")
        assert allowed.action == "allow"
        assert allowed.reason == "explicit_allowlist"

        # NT6 mandatory allowlist still wins over a custom block (edu.vn not in custom blocks here, but edu is always allow)
        assert dns_filter.evaluate("portal.hcmus.edu.vn").reason == "nt6_allowlist"
    finally:
        store.close()


def test_apply_policy_to_dns_filter_replaces_domains_on_update(tmp_path):
    store = EventStore(str(tmp_path / "agent.sqlite3"), device_id="dev-1", child_id="child-1")
    dns_filter = DNSPolicyFilter()
    service = AgentService(store=store, activity_source=None, dns_filter=dns_filter)
    try:
        # First policy blocks blocked-demo.example
        service.policy = parse_policy(_policy_payload())
        service._apply_policy_to_dns_filter()
        assert dns_filter.evaluate("blocked-demo.example").action == "block"

        # Second policy removes that block and allows a new domain (update replaces lists)
        updated = _policy_payload(blocked_domains=["new-blocked.example"], allowed_domains=[])
        service.policy = parse_policy(updated)
        service._apply_policy_to_dns_filter()

        assert dns_filter.evaluate("blocked-demo.example").action == "allow"
        assert dns_filter.evaluate("sub.new-blocked.example").action == "block"
    finally:
        store.close()
