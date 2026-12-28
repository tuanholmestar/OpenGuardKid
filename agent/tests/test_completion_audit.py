"""Comprehensive completion audit test suite for OpenGuard Kids Windows Agent (TV1).

Covers:
1. DNS Proxy (allowed, custom blocked, subdomain, NXDOMAIN vs sinkhole, events, NT6 allowlist,
   duplicate/malformed domains, legacy policy without blocked_domains).
2. App Blocking (monitor vs enforcement mode, child process tree termination, SHA-256 rename
   matching, protected process immunity, AccessDenied failure handling).
3. Quota & Deduplication (10/5/1 min warnings, 60s grace period, monotonic timing, 30s
   blocked_app duplicate suppression, daily reset, bonus_15m recovery).
4. WebSocket Urgent Channel (HTTP 403 & close 4001 recovery via on_auth_refresh, AgentService
   token-refresh WS recovery, permanent stop on revoked token + heartbeat polling fallback).
5. M6 Time Sync (clock rollback, clock forward, server time anchor/offset, monotonic elapsed,
   quota immunity to system clock manipulation).
6. M5 Fault Tolerance (offline SQLite event outbox during network loss, cached policy
   enforcement while backend unavailable, full state/event/usage recovery across restart).
"""

import asyncio
import json
import socket
import struct
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from unittest.mock import AsyncMock, MagicMock, patch

import psutil
import pytest
import websockets
from websockets.frames import Close

from agent.config import AgentConfig
from agent.core.activity import ActivitySample
from agent.core.clock import MonotonicClock
from agent.core.dns_proxy import (
    QTYPE_A,
    QTYPE_AAAA,
    DNSPolicyFilter,
    LocalDNSProxy,
    build_a_record_response,
    build_dns_query,
    parse_dns_query,
)
from agent.core.http_client import AgentConnectionError, HTTPClient
from agent.core.policy import AgentPolicy, parse_policy
from agent.core.process_controller import (
    EnforcementAction,
    ProcessController,
    ProcessInfo,
)
from agent.service.agent_service import AgentService, PolicySource
from agent.service.heartbeat import HeartbeatResult
from agent.service.ws_agent_client import WebSocketAgentClient


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


class _StaticActivitySource:
    def __init__(self, sample: ActivitySample):
        self.current = sample

    def sample(self) -> ActivitySample:
        return self.current


def _make_policy_dict(
    *,
    policy_id: str = "pol_audit_001",
    version: int = 1,
    timezone_name: str = "UTC",
    weekday_limit_min: int = 60,
    weekend_limit_min: int = 120,
    app_rules: Optional[List[Dict[str, Any]]] = None,
    blocked_domains: Optional[List[str]] = None,
    allowed_domains: Optional[List[str]] = None,
    include_domain_fields: bool = True,
) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "id": policy_id,
        "version": version,
        "name": "Audit Policy",
        "timezone": timezone_name,
        "weekday_limit_min": weekday_limit_min,
        "weekend_limit_min": weekend_limit_min,
        "schedule_matrix": [[1] * 48 for _ in range(7)],
        "group_limits": {},
        "app_rules": app_rules or [],
        "blocked_web_categories": ["adult"],
        "safe_search_enabled": True,
    }
    if include_domain_fields:
        payload["blocked_domains"] = blocked_domains if blocked_domains is not None else []
        payload["allowed_domains"] = allowed_domains if allowed_domains is not None else []
    return payload


def _make_dev_config(backend_url: str = "http://localhost:8000") -> AgentConfig:
    return AgentConfig(
        backend_base_url=backend_url,
        agent_version="0.1.0",
        http_timeout_seconds=5.0,
        pairing_code=None,
        child_id="child_audit_1",
        device_name="AuditPC",
        log_level="INFO",
        ed25519_public_key_pem=None,
        ed25519_key_id=None,
        env="development",
        allow_checksum_only_dev=True,
    )


def _extract_rcode_and_ancount(packet: bytes) -> tuple[int, int]:
    _tx_id, flags, _qd, ancount, _ns, _ar = struct.unpack("!HHHHHH", packet[:12])
    return (flags & 0x000F), ancount


# ===========================================================================
# 1. DNS Proxy Tests
# ===========================================================================


@pytest.mark.asyncio
async def test_dns_proxy_allowed_blocked_subdomain_events_and_nt6_override(tmp_path):
    """Verify allowed forwarding, custom domain & subdomain blocking, events, and NT6 override."""
    from agent.storage.event_store import EventStore

    store = EventStore(str(tmp_path / "dns_audit.sqlite3"), device_id="dev_1", child_id="child_1")
    dns_filter = DNSPolicyFilter()
    service = AgentService(
        store=store,
        activity_source=_StaticActivitySource(ActivitySample("active", "msedge.exe", 0)),
        dns_filter=dns_filter,
    )
    service.policy = parse_policy(
        _make_policy_dict(
            blocked_domains=[
                "example.com",
                # Attempt to block NT6 mandatory allowlist domains (must NEVER be blocked)
                "edu.vn",
                "gov.vn",
                "tongdai111.vn",
                "sosvietnam.org",
            ],
        )
    )
    service._apply_policy_to_dns_filter()

    forwarded_domains: List[str] = []

    def _fake_upstream(pkt: bytes) -> bytes:
        parsed = parse_dns_query(pkt)
        assert parsed is not None
        forwarded_domains.append(parsed.domain)
        return build_a_record_response(pkt, parsed, "93.184.216.34")

    proxy = LocalDNSProxy(
        dns_filter,
        listen_port=0,
        upstream_host="1.1.1.1",
        use_nxdomain=False,
        on_event=service.record_dns_event,
        upstream_forwarder=_fake_upstream,
    )

    try:
        # 1. Allowed domain -> forwarded upstream + domain_query event
        q_allowed = build_dns_query("wikipedia.org", qtype=QTYPE_A, tx_id=0x1001)
        r_allowed = await proxy.handle_packet(q_allowed)
        assert r_allowed is not None
        rcode, ancount = _extract_rcode_and_ancount(r_allowed)
        assert rcode == 0 and ancount == 1
        assert r_allowed[-4:] == socket.inet_aton("93.184.216.34")
        assert "wikipedia.org" in forwarded_domains

        # 2. Blocked custom domain (example.com) -> sinkhole 0.0.0.0 + blocked_domain event
        q_blocked = build_dns_query("example.com", qtype=QTYPE_A, tx_id=0x1002)
        r_blocked = await proxy.handle_packet(q_blocked)
        assert r_blocked is not None
        rcode, ancount = _extract_rcode_and_ancount(r_blocked)
        assert rcode == 0 and ancount == 1
        assert r_blocked[-4:] == socket.inet_aton("0.0.0.0")
        assert "example.com" not in forwarded_domains

        # 3. Subdomain of blocked custom domain (sub.example.com) -> blocked
        q_sub = build_dns_query("sub.example.com", qtype=QTYPE_A, tx_id=0x1003)
        r_sub = await proxy.handle_packet(q_sub)
        assert r_sub is not None
        assert r_sub[-4:] == socket.inet_aton("0.0.0.0")
        assert "sub.example.com" not in forwarded_domains

        # 4. NT6 mandatory allowlist override -> always allowed & forwarded
        for nt6_host in ("hocsinh.edu.vn", "dichvucong.gov.vn", "tongdai111.vn", "sosvietnam.org"):
            q_nt6 = build_dns_query(nt6_host, qtype=QTYPE_A, tx_id=0x1004)
            r_nt6 = await proxy.handle_packet(q_nt6)
            assert r_nt6 is not None
            assert r_nt6[-4:] == socket.inet_aton("93.184.216.34")
            assert nt6_host in forwarded_domains

        # Verify SQLite events (NT2 bare domain only)
        events = store.pending_events(limit=50)
        domain_queries = [e for e in events if e["type"] == "domain_query"]
        blocked_events = [e for e in events if e["type"] == "blocked_domain"]
        assert {e["subject"] for e in blocked_events} == {"example.com", "sub.example.com"}
        assert "wikipedia.org" in {e["subject"] for e in domain_queries}
        assert "tongdai111.vn" in {e["subject"] for e in domain_queries}
        for ev in [*domain_queries, *blocked_events]:
            assert "://" not in (ev["subject"] or "")
            assert "/" not in (ev["subject"] or "")
    finally:
        store.close()


@pytest.mark.asyncio
async def test_dns_proxy_nxdomain_vs_sinkhole_and_malformed_or_legacy_policy():
    """Verify NXDOMAIN vs 0.0.0.0/:: sinkhole, duplicate/malformed domains, and legacy policy."""
    # Duplicate + malformed + URL-wrapped domain entries normalize cleanly to bare domains
    dns_filter = DNSPolicyFilter(
        blocked_domains=[
            "EXAMPLE.COM",
            "  example.com. ",
            "https://example.com/secret/path?token=123#frag",
            "",
            "   ",
            "://",
        ],
        safe_search_enabled=False,
    )
    assert dns_filter.blocked_domains == {"example.com"}
    assert dns_filter.evaluate("").action == "allow"
    assert dns_filter.evaluate("   ").action == "allow"
    assert dns_filter.evaluate("sub.EXAMPLE.com").action == "block"

    # Sinkhole mode (use_nxdomain=False): A -> 0.0.0.0, AAAA -> ::
    sinkhole_proxy = LocalDNSProxy(dns_filter, listen_port=0, use_nxdomain=False)
    q_a = build_dns_query("example.com", qtype=QTYPE_A)
    resp_a = await sinkhole_proxy.handle_packet(q_a)
    assert resp_a is not None
    assert _extract_rcode_and_ancount(resp_a) == (0, 1)
    assert resp_a[-4:] == socket.inet_aton("0.0.0.0")

    q_aaaa = build_dns_query("example.com", qtype=QTYPE_AAAA)
    resp_aaaa = await sinkhole_proxy.handle_packet(q_aaaa)
    assert resp_aaaa is not None
    assert _extract_rcode_and_ancount(resp_aaaa) == (0, 1)
    assert resp_aaaa[-16:] == socket.inet_pton(socket.AF_INET6, "::")

    # NXDOMAIN mode (use_nxdomain=True): RCODE=3, ANCOUNT=0
    nx_proxy = LocalDNSProxy(dns_filter, listen_port=0, use_nxdomain=True)
    resp_nx = await nx_proxy.handle_packet(q_a)
    assert resp_nx is not None
    assert _extract_rcode_and_ancount(resp_nx) == (3, 0)

    # Legacy policy payload without blocked_domains / allowed_domains keys
    legacy_policy = parse_policy(_make_policy_dict(include_domain_fields=False))
    assert legacy_policy.blocked_domains == ()
    assert legacy_policy.allowed_domains == ()
    dns_filter.update_from_policy(
        blocked_web_categories=legacy_policy.blocked_web_categories,
        safe_search_enabled=legacy_policy.safe_search_enabled,
        blocked_domains=legacy_policy.blocked_domains,
        allowed_domains=legacy_policy.allowed_domains,
    )
    assert dns_filter.blocked_domains == set()
    assert dns_filter.evaluate("example.com").action == "allow"


@pytest.mark.asyncio
async def test_hcmus_safe_60_domain_corpus_and_doh_canary():
    """Verify Appendix Page 11 safe 60-domain corpus, 0% edu false positives, and Firefox DoH canary NXDOMAIN."""
    # 20 safe education & child-protection domains (strictly safe/neutral; zero adult domains)
    education_domains = [
        "hcmus.edu.vn",
        "portal.hcmus.edu.vn",
        "courses.hcmus.edu.vn",
        "fit.hcmus.edu.vn",
        "vnu.edu.vn",
        "uit.edu.vn",
        "hust.edu.vn",
        "moet.gov.vn",
        "dichvucong.gov.vn",
        "mic.gov.vn",
        "tongdai111.vn",
        "www.tongdai111.vn",
        "111.gov.vn",
        "sosvietnam.org",
        "www.sosvietnam.org",
        "childhelpline.org",
        "khanacademy.org",
        "olm.vn",
        "vio.edu.vn",
        "hocmai.vn",
    ]
    assert len(education_domains) == 20

    # 5 DoH endpoints including Firefox DoH canary (use-application-dns.net)
    doh_domains = [
        "dns.google",
        "cloudflare-dns.com",
        "mozilla.cloudflare-dns.com",
        "dns.quad9.net",
        "use-application-dns.net",
    ]
    assert len(doh_domains) == 5

    # 10 simulated neutral blocked domains + 8 social + 7 gaming domains
    sim_blocked_domains = [f"sim-blocked-{i:02d}.example" for i in range(1, 11)]
    social_domains = [
        "facebook.com",
        "instagram.com",
        "tiktok.com",
        "twitter.com",
        "x.com",
        "snapchat.com",
        "reddit.com",
        "threads.net",
    ]
    gaming_domains = [
        "roblox.com",
        "steampowered.com",
        "store.steampowered.com",
        "epicgames.com",
        "garena.vn",
        "leagueoflegends.com",
        "minecraft.net",
    ]
    blocked_corpus_domains = sim_blocked_domains + social_domains + gaming_domains
    assert len(blocked_corpus_domains) == 25

    # 10 subdomain probes across simulated/social/gaming groups (20 + 5 + 25 + 10 = 60 corpus checks)
    subdomain_probes = [
        "cdn.sim-blocked-01.example",
        "api.sim-blocked-05.example",
        "static.sim-blocked-10.example",
        "m.facebook.com",
        "www.instagram.com",
        "www.tiktok.com",
        "www.roblox.com",
        "cdn.steampowered.com",
        "na.leagueoflegends.com",
        "sub.use-application-dns.net",
    ]
    assert len(education_domains) + len(doh_domains) + len(blocked_corpus_domains) + len(subdomain_probes) == 60

    # Strict policy: blocks social, gaming, simulated neutral domains, and attempts to block NT6 roots
    dns_filter = DNSPolicyFilter(
        blocked_categories=["social", "gaming"],
        blocked_domains=[
            *sim_blocked_domains,
            "threads.net",
            "minecraft.net",
            # Attempt to override NT6 mandatory allowlist (must never cause false positives)
            "edu.vn",
            "gov.vn",
            "tongdai111.vn",
            "sosvietnam.org",
            "khanacademy.org",
        ],
        safe_search_enabled=True,
    )

    forwarded_domains: List[str] = []

    def _fake_upstream(pkt: bytes) -> bytes:
        parsed = parse_dns_query(pkt)
        assert parsed is not None
        forwarded_domains.append(parsed.domain)
        return build_a_record_response(pkt, parsed, "93.184.216.34")

    # Even with use_nxdomain=False (0.0.0.0 sinkhole mode), use-application-dns.net MUST get RCODE=3
    proxy = LocalDNSProxy(
        dns_filter,
        listen_port=0,
        use_nxdomain=False,
        upstream_forwarder=_fake_upstream,
    )

    # 1. Education/protection corpus: 20/20 allowed -> 0% false positives
    edu_blocked = [d for d in education_domains if dns_filter.evaluate(d).action != "allow"]
    assert edu_blocked == []
    for d in education_domains:
        resp = await proxy.handle_packet(build_dns_query(d, qtype=QTYPE_A))
        assert resp is not None
        assert _extract_rcode_and_ancount(resp) == (0, 1)
        assert resp[-4:] == socket.inet_aton("93.184.216.34")
    assert set(education_domains).issubset(set(forwarded_domains))

    # 2. DoH endpoints: 5/5 blocked, and DoH canary returns NXDOMAIN (RCODE=3) even when use_nxdomain=False
    for d in doh_domains:
        decision = dns_filter.evaluate(d)
        assert decision.action == "block"
        resp = await proxy.handle_packet(build_dns_query(d, qtype=QTYPE_A))
        assert resp is not None
        rcode, ancount = _extract_rcode_and_ancount(resp)
        if d == "use-application-dns.net":
            assert decision.reason == "doh_canary"
            assert (rcode, ancount) == (3, 0)
        else:
            assert decision.reason == "doh_endpoint"
            assert (rcode, ancount) == (0, 1)
            assert resp[-4:] == socket.inet_aton("0.0.0.0")

    # 3. Simulated neutral + social + gaming + subdomains: >= 95% (100%) blocked
    target_block_domains = blocked_corpus_domains + subdomain_probes
    blocked_hits = sum(1 for d in target_block_domains if dns_filter.evaluate(d).action == "block")
    block_rate = blocked_hits / len(target_block_domains)
    assert block_rate >= 0.95
    assert blocked_hits == len(target_block_domains)

    # Subdomain of DoH canary also returns NXDOMAIN (RCODE=3) when use_nxdomain=False
    canary_sub_resp = await proxy.handle_packet(
        build_dns_query("sub.use-application-dns.net", qtype=QTYPE_A)
    )
    assert canary_sub_resp is not None
    assert _extract_rcode_and_ancount(canary_sub_resp) == (3, 0)


# ===========================================================================
# 2. App Blocking & Process Tree Enforcement Tests
# ===========================================================================


class _FakePsutilProc:
    """Deterministic fake `psutil.Process` for testing tree termination, kill fallback, & errors."""

    def __init__(
        self,
        pid: int,
        name: str,
        *,
        children: Optional[List["_FakePsutilProc"]] = None,
        timeout_on_wait: bool = False,
        survive_kill: bool = False,
        access_denied_on_terminate: bool = False,
        events: Optional[List[str]] = None,
    ):
        self.pid = pid
        self._name = name
        self._children = list(children or [])
        self._timeout_on_wait = timeout_on_wait
        self._survive_kill = survive_kill
        self._access_denied_on_terminate = access_denied_on_terminate
        self._running = True
        self._killed = False
        self.events = events if events is not None else []

    def name(self) -> str:
        return self._name

    def children(self, recursive: bool = True) -> List["_FakePsutilProc"]:
        return list(self._children)

    def terminate(self) -> None:
        self.events.append(f"terminate:{self.pid}")
        if self._access_denied_on_terminate:
            raise psutil.AccessDenied(pid=self.pid, name=self._name)
        if not self._timeout_on_wait:
            self._running = False

    def wait(self, timeout: Optional[float] = None) -> int:
        self.events.append(f"wait:{self.pid}")
        if self._running and self._timeout_on_wait and not self._killed:
            raise psutil.TimeoutExpired(seconds=timeout or 0.0, pid=self.pid, name=self._name)
        return 0

    def kill(self) -> None:
        self.events.append(f"kill:{self.pid}")
        self._killed = True
        if not self._survive_kill:
            self._running = False

    def is_running(self) -> bool:
        return self._running


def test_app_blocking_monitor_vs_enforcement_sha256_protected_and_access_denied(tmp_path):
    """Verify monitor vs enforcement mode, child tree kill, SHA-256, protection, and AccessDenied."""
    from agent.storage.event_store import EventStore

    blocked_sha = "f" * 64
    policy = parse_policy(
        _make_policy_dict(
            app_rules=[
                {
                    "id": "rule_roblox",
                    "name": "Roblox",
                    "process_name": "RobloxPlayerBeta.exe",
                    "sha256": blocked_sha,
                    "group": "games",
                    "blocked": True,
                }
            ]
        )
    )

    running_procs = [
        ProcessInfo(pid=4, name="System"),
        ProcessInfo(pid=400, name="explorer.exe", exe=r"C:\Windows\explorer.exe"),
        ProcessInfo(pid=777, name="agent_self.exe", exe=r"C:\Agent\agent_self.exe"),
        ProcessInfo(pid=8001, name="renamed_bypass.exe", exe=r"C:\Games\renamed_bypass.exe"),
    ]

    # A. Monitor mode (dry_run=True): terminated=False, mode="monitor", terminator untouched
    store_mon = EventStore(str(tmp_path / "mon.sqlite3"), device_id="dev_1", child_id="child_1")
    mon_terminated: List[int] = []
    mon_controller = ProcessController(
        protected_pids={777},
        process_enumerator=lambda: running_procs,
        terminator=lambda pid: (mon_terminated.append(pid) or True, None),
        hash_provider=lambda exe: blocked_sha if "renamed_bypass" in exe else "0" * 64,
        dry_run=True,
    )
    mon_service = AgentService(
        store=store_mon,
        activity_source=_StaticActivitySource(ActivitySample("active", "renamed_bypass.exe", 0)),
        process_controller=mon_controller,
    )
    mon_service.policy = policy
    try:
        t0 = datetime(2026, 12, 28, 9, 0, tzinfo=timezone.utc)
        mon_service.poll_once(t0)
        assert mon_terminated == []
        assert len(mon_service.last_enforcement_actions) == 1
        act = mon_service.last_enforcement_actions[0]
        assert act.pid == 8001
        assert act.terminated is False
        assert act.mode == "monitor"

        ev = [e for e in store_mon.pending_events() if e["type"] == "blocked_app"][0]
        assert ev["subject"] == "renamed_bypass.exe"
        assert ev["mode"] == "monitor"
        assert ev["terminated"] is False
    finally:
        store_mon.close()

    # B. Enforcement mode: child process tree terminated BEFORE parent, protected child skipped,
    #    TimeoutExpired escalates to kill(), and !is_running() verified.
    call_log: List[str] = []
    child_worker = _FakePsutilProc(8002, "RobloxCrashHandler.exe", timeout_on_wait=True, events=call_log)
    protected_child = _FakePsutilProc(8003, "conhost.exe", events=call_log)  # in PROTECTED_PROCESSES
    parent_proc = _FakePsutilProc(
        8001,
        "renamed_bypass.exe",
        children=[child_worker, protected_child],
        timeout_on_wait=True,
        events=call_log,
    )

    enf_controller = ProcessController(
        protected_pids={777},
        process_enumerator=lambda: running_procs,
        hash_provider=lambda exe: blocked_sha if "renamed_bypass" in exe else "0" * 64,
        dry_run=False,
    )
    with patch("agent.core.process_controller.psutil.Process", return_value=parent_proc):
        actions = enf_controller.enforce(policy, device_locked=True)

    assert len(actions) == 1
    assert actions[0].pid == 8001
    assert actions[0].terminated is True
    assert actions[0].mode == "enforcement"
    assert actions[0].error is None
    # Child worker terminated BEFORE parent, protected child (8003 conhost.exe) never touched!
    assert call_log.index("terminate:8002") < call_log.index("terminate:8001")
    assert "kill:8002" in call_log
    assert "kill:8001" in call_log
    assert not any("8003" in entry for entry in call_log)

    # C. Still running after kill -> NEVER returns terminated=True
    unstoppable = _FakePsutilProc(8001, "renamed_bypass.exe", timeout_on_wait=True, survive_kill=True)
    with patch("agent.core.process_controller.psutil.Process", return_value=unstoppable):
        ok_still, err_still = enf_controller._default_terminate(8001)
    assert ok_still is False
    assert err_still is not None and "still running" in err_still

    # D. AccessDenied -> terminated=False and error recorded in blocked_app event details
    store_err = EventStore(str(tmp_path / "err.sqlite3"), device_id="dev_1", child_id="child_1")
    denied_proc = _FakePsutilProc(8001, "renamed_bypass.exe", access_denied_on_terminate=True)
    err_service = AgentService(
        store=store_err,
        activity_source=_StaticActivitySource(ActivitySample("active", "renamed_bypass.exe", 0)),
        process_controller=enf_controller,
    )
    err_service.policy = policy
    try:
        with patch("agent.core.process_controller.psutil.Process", return_value=denied_proc):
            err_service.poll_once(datetime(2026, 12, 28, 10, 0, tzinfo=timezone.utc))
        assert len(err_service.last_enforcement_actions) == 1
        denied_act = err_service.last_enforcement_actions[0]
        assert denied_act.terminated is False
        assert denied_act.mode == "enforcement"
        assert denied_act.error and "Access denied" in denied_act.error

        err_ev = [e for e in store_err.pending_events() if e["type"] == "blocked_app"][0]
        assert err_ev["terminated"] is False
        assert err_ev["mode"] == "enforcement"
        assert "Access denied" in err_ev["error"]
    finally:
        store_err.close()


def test_app_blocking_real_os_child_process_tree_termination():
    """Spawn a real parent + child OS process tree and verify _default_terminate kills both."""
    script = (
        "import subprocess, sys, time\n"
        "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])\n"
        "print(child.pid, flush=True)\n"
        "time.sleep(30)\n"
    )
    parent = subprocess.Popen(
        [sys.executable, "-c", script],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    child_pid: Optional[int] = None
    try:
        assert parent.stdout is not None
        line = parent.stdout.readline().strip()
        child_pid = int(line)
        assert psutil.pid_exists(parent.pid)
        assert psutil.pid_exists(child_pid)

        controller = ProcessController(dry_run=False)
        terminated, error = controller._default_terminate(parent.pid)
        assert terminated is True
        assert error is None
        assert not psutil.pid_exists(parent.pid)
        assert not psutil.pid_exists(child_pid)
    finally:
        for pid in (child_pid, parent.pid):
            if pid and psutil.pid_exists(pid):
                try:
                    psutil.Process(pid).kill()
                except psutil.NoSuchProcess:
                    pass
        try:
            parent.wait(timeout=2.0)
        except Exception:
            pass


# ===========================================================================
# 3. Quota, Grace Period, Dedup, Daily Reset, & Bonus Time Tests
# ===========================================================================


def test_quota_warnings_grace_period_dedup_daily_reset_and_bonus_recovery(tmp_path, monkeypatch):
    """Verify 10/5/1m warnings, 60s grace period, 30s blocked_app dedup, daily reset, and bonus_15m."""
    from agent.storage.event_store import EventStore

    fake_mono = {"t": 1000.0}
    monkeypatch.setattr("time.monotonic", lambda: fake_mono["t"])

    store = EventStore(str(tmp_path / "quota.sqlite3"), device_id="dev_1", child_id="child_1")
    terminated_calls: List[int] = []
    # Monitor mode / failed termination scenarios keep PID alive across polls; use monitor mode
    # first to verify 30s deduplication, then switch dry_run=False for active enforcement.
    controller = ProcessController(
        protected_pids={1},
        process_enumerator=lambda: [ProcessInfo(pid=9100, name="game.exe", exe=r"C:\Games\game.exe")],
        terminator=lambda pid: (terminated_calls.append(pid) or True, None),
        dry_run=False,
    )
    policy = parse_policy(
        _make_policy_dict(
            policy_id="pol_quota_1",
            timezone_name="UTC",
            weekday_limit_min=15,  # 900s quota (Monday 2026-12-28)
        )
    )
    service = AgentService(
        store=store,
        activity_source=_StaticActivitySource(ActivitySample("active", "game.exe", 0)),
        poll_seconds=30,
        process_controller=controller,
    )
    service.policy = policy

    try:
        # Monday 2026-12-28 (weekday -> 15 min = 900s quota)
        day1 = datetime(2026, 12, 28, 8, 0, tzinfo=timezone.utc)
        # Seed 5 min (300s) -> 10 min (600s) remaining -> triggers 10m warning
        store.record_usage(day1.date(), "game.exe", 300, day1)
        service.poll_once(day1)

        # Add 5 min (total 600s) -> 5 min (300s) remaining -> triggers 5m warning
        fake_mono["t"] += 1.0
        store.record_usage(day1.date(), "game.exe", 300, day1 + timedelta(minutes=5))
        service._last_poll_mono = None  # prevent synthetic double-counting on manual seed
        service.poll_once(day1 + timedelta(minutes=5))

        # Add 4 min (total 840s) -> 1 min (60s) remaining -> triggers 1m warning
        fake_mono["t"] += 1.0
        store.record_usage(day1.date(), "game.exe", 240, day1 + timedelta(minutes=9))
        service._last_poll_mono = None
        service.poll_once(day1 + timedelta(minutes=9))

        warnings = [
            e["remaining_minutes"]
            for e in store.pending_events(limit=200)
            if e["type"] == "usage_warning"
        ]
        assert warnings == [10, 5, 1]
        assert terminated_calls == []

        # Poll +60s via monotonic timing -> total 900s == quota!
        # Quota reached + 60s grace period starts; app MUST NOT be terminated during grace period!
        t_grace_start = day1 + timedelta(minutes=10)
        fake_mono["t"] += 60.0
        service.poll_once(t_grace_start)
        assert store.daily_usage_seconds(day1.date()) == 900
        event_types = {e["type"] for e in store.pending_events(limit=200)}
        assert "quota_reached" in event_types
        assert "grace_period_started" in event_types
        assert "grace_period_elapsed" not in event_types
        assert terminated_calls == []

        # +30s monotonic (total 930s, 30s into 60s grace) -> still in grace period!
        fake_mono["t"] += 30.0
        service.poll_once(t_grace_start + timedelta(seconds=30))
        assert store.daily_usage_seconds(day1.date()) == 930
        assert terminated_calls == []

        # +30s monotonic (total 960s, 60s grace elapsed) -> grace_period_elapsed + terminated!
        fake_mono["t"] += 30.0
        t_enforced = t_grace_start + timedelta(seconds=60)
        service.poll_once(t_enforced)
        assert store.daily_usage_seconds(day1.date()) == 960
        assert terminated_calls == [9100]
        blocked_events = [e for e in store.pending_events(limit=200) if e["type"] == "blocked_app"]
        assert len(blocked_events) == 1

        # Poll again 10s later (< 30s dedup window) with same PID/reason/outcome -> suppressed!
        fake_mono["t"] += 10.0
        service.poll_once(t_enforced + timedelta(seconds=10))
        blocked_events_10s = [e for e in store.pending_events(limit=200) if e["type"] == "blocked_app"]
        assert len(blocked_events_10s) == 1

        # Poll again +25s later (35s >= 30s dedup window) -> emitted again!
        fake_mono["t"] += 25.0
        service.poll_once(t_enforced + timedelta(seconds=35))
        blocked_events_35s = [e for e in store.pending_events(limit=200) if e["type"] == "blocked_app"]
        assert len(blocked_events_35s) == 2

        # Bonus time recovery: parent grants bonus_15m (+900s -> effective quota 1800s > ~1005s used)
        terminated_before_bonus = len(terminated_calls)
        service.command_state.apply_command(
            {"id": "cmd_bonus_1", "command_type": "bonus_15m"},
            t_enforced + timedelta(seconds=40),
            local_date=day1.date(),
        )
        fake_mono["t"] += 10.0
        service.poll_once(t_enforced + timedelta(seconds=45))
        # No new termination after bonus time granted!
        assert len(terminated_calls) == terminated_before_bonus

        # Daily reset: next calendar day (Tuesday 2026-12-29) starts with 0s used and 0 bonus
        day2 = datetime(2026, 12, 29, 8, 0, tzinfo=timezone.utc)
        service._last_poll_mono = None
        fake_mono["t"] += 10.0
        service.poll_once(day2)
        assert store.daily_usage_seconds(day2.date()) == 0
        assert service.command_state.effective_bonus_minutes(day2.date()) == 0
        assert len(terminated_calls) == terminated_before_bonus
    finally:
        store.close()


# ===========================================================================
# 4. WebSocket 403 / 4001 Recovery & Revoked-Token Fallback Tests
# ===========================================================================


@pytest.mark.asyncio
async def test_websocket_403_and_4001_recovery_via_on_auth_refresh():
    """Verify WebSocketAgentClient recovers from HTTP 403 and close 4001 via on_auth_refresh."""
    # Case A: HTTP 403 pre-accept rejection -> on_auth_refresh returns fresh token -> connects & ACKs
    received_commands = []
    seen_headers: List[str] = []
    refresh_calls = {"count": 0}

    async def _refresh_403() -> str:
        refresh_calls["count"] += 1
        return "fresh-token-after-403"

    connected_evt = asyncio.Event()
    sent_frames: List[str] = []

    class _ActiveWS:
        state = MagicMock(name="OPEN")
        open = True

        def __init__(self):
            self._yielded = False

        def __aiter__(self):
            return self

        async def __anext__(self):
            if not self._yielded:
                self._yielded = True
                return json.dumps(
                    {
                        "type": "urgent_command",
                        "command_id": "cmd-ws-1",
                        "command_type": "lock",
                        "parameters": {"message": "Ngủ thôi con"},
                    }
                )
            connected_evt.set()
            await asyncio.sleep(10)
            raise StopAsyncIteration

        async def send(self, payload: str):
            sent_frames.append(payload)

        async def close(self):
            self.open = False

    ws_instance = _ActiveWS()
    ws_instance.state.name = "OPEN"

    async def _on_cmd(cmd):
        received_commands.append(cmd)
        await client_403.send_ack(cmd.command_id)

    client_403 = WebSocketAgentClient(
        ws_url="http://localhost:8000",
        device_token="expired-startup-token",
        on_command=_on_cmd,
        on_auth_refresh=_refresh_403,
        max_reconnect_delay=0.01,
    )

    def _connect_403_then_ok(url, **kwargs):
        auth = kwargs["additional_headers"]["Authorization"]
        seen_headers.append(auth)
        if auth == "Bearer expired-startup-token":
            exc = websockets.InvalidStatus(MagicMock())
            exc.response = MagicMock(status_code=403)

            async def _fail():
                raise exc
                yield  # pragma: no cover

            return _fail()

        async def _ok():
            yield ws_instance

        return _ok()

    with patch("agent.service.ws_agent_client.ws_client.connect", side_effect=_connect_403_then_ok):
        await client_403.connect()
        await asyncio.wait_for(connected_evt.wait(), timeout=2.0)
        assert client_403._auth_failed is False
        assert refresh_calls["count"] == 1
        assert seen_headers == ["Bearer expired-startup-token", "Bearer fresh-token-after-403"]
        assert len(received_commands) == 1
        assert received_commands[0].command_id == "cmd-ws-1"
        assert len(sent_frames) == 1
        assert json.loads(sent_frames[0])["command_id"] == "cmd-ws-1"
        await client_403.disconnect()

    # Case B: Close code 4001 -> on_auth_refresh returns fresh token -> reconnects cleanly
    seen_4001: List[str] = []
    reconnected_4001 = asyncio.Event()

    class _Close4001ThenStayWS:
        def __init__(self, fail_4001: bool):
            self._fail_4001 = fail_4001
            self.open = True

        def __aiter__(self):
            return self

        async def __anext__(self):
            if self._fail_4001:
                raise websockets.ConnectionClosed(Close(4001, "token expired"), None)
            reconnected_4001.set()
            await asyncio.sleep(10)
            raise StopAsyncIteration

        async def close(self):
            self.open = False

    client_4001 = WebSocketAgentClient(
        ws_url="http://localhost:8000",
        device_token="stale-4001-token",
        on_auth_refresh=lambda: "fresh-4001-token",
        max_reconnect_delay=0.01,
    )

    def _connect_4001_then_ok(url, **kwargs):
        auth = kwargs["additional_headers"]["Authorization"]
        seen_4001.append(auth)

        async def _gen():
            yield _Close4001ThenStayWS(fail_4001=(auth == "Bearer stale-4001-token"))

        return _gen()

    with patch("agent.service.ws_agent_client.ws_client.connect", side_effect=_connect_4001_then_ok):
        await client_4001.connect()
        await asyncio.wait_for(reconnected_4001.wait(), timeout=2.0)
        assert client_4001._auth_failed is False
        assert seen_4001 == ["Bearer stale-4001-token", "Bearer fresh-4001-token"]
        await client_4001.disconnect()


@pytest.mark.asyncio
async def test_websocket_permanent_stop_on_revoked_token_and_heartbeat_polling_fallback(tmp_path):
    """Verify permanent WS stop on revoked token (no infinite loop) while heartbeat fallback works,
    and verify AgentService recovers WS when heartbeat later rotates to a new valid token."""
    from agent.storage.event_store import EventStore

    # 1. Even if on_auth_refresh returns a different token that is ALSO rejected with 403,
    #    on_auth_refresh is invoked AT MOST ONCE per consecutive failure streak and stops!
    refresh_attempts = {"count": 0}
    connect_attempts = {"count": 0}

    def _still_revoked_refresh():
        refresh_attempts["count"] += 1
        return f"still-revoked-{refresh_attempts['count']}"

    revoked_client = WebSocketAgentClient(
        ws_url="http://localhost:8000",
        device_token="revoked-tok-0",
        on_auth_refresh=_still_revoked_refresh,
        max_reconnect_delay=0.01,
    )

    def _always_403(url, **kwargs):
        connect_attempts["count"] += 1
        exc = websockets.InvalidStatus(MagicMock())
        exc.response = MagicMock(status_code=403)

        async def _fail():
            raise exc
            yield  # pragma: no cover

        return _fail()

    with patch("agent.service.ws_agent_client.ws_client.connect", side_effect=_always_403):
        await revoked_client.connect()
        await asyncio.wait_for(revoked_client._task, timeout=2.0)
        assert revoked_client._auth_failed is True
        assert refresh_attempts["count"] == 1
        assert connect_attempts["count"] == 2  # initial + 1 post-refresh retry, then permanent stop!

    # 2. AgentService: WS fails with 403 while refresh unavailable -> heartbeat polling fallback
    #    continues delivering commands AND once token rotates, heartbeat triggers _ensure_ws_client!
    store = EventStore(str(tmp_path / "ws_fallback.sqlite3"), device_id="dev_1", child_id="child_audit_1")
    token_box = {"token": "expired-tok"}
    http_client = MagicMock(spec=HTTPClient)
    http_client.refresh_callback = None

    service = AgentService(
        store=store,
        activity_source=_StaticActivitySource(ActivitySample("active", "notepad.exe", 0)),
        config=_make_dev_config(),
        http_client=http_client,
        device_token_provider=lambda: token_box["token"],
    )

    ws_seen_tokens: List[str] = []
    ws_recovered = asyncio.Event()

    class _IdleOpenWS:
        open = True

        def __aiter__(self):
            return self

        async def __anext__(self):
            ws_recovered.set()
            await asyncio.sleep(10)
            raise StopAsyncIteration

        async def close(self):
            self.open = False

    def _ws_403_until_rotated(url, **kwargs):
        auth = kwargs["additional_headers"]["Authorization"]
        ws_seen_tokens.append(auth)
        if auth != "Bearer rotated-good-tok":
            exc = websockets.InvalidStatus(MagicMock())
            exc.response = MagicMock(status_code=403)

            async def _fail():
                raise exc
                yield  # pragma: no cover

            return _fail()

        async def _ok():
            yield _IdleOpenWS()

        return _ok()

    try:
        with (
            patch("agent.service.ws_agent_client.ws_client.connect", side_effect=_ws_403_until_rotated),
            patch("agent.service.agent_service.send_heartbeat", new_callable=AsyncMock) as mock_hb,
            patch("agent.service.agent_service.acknowledge_command", new_callable=AsyncMock) as mock_ack,
            patch(
                "agent.service.agent_service.fetch_device_access_requests",
                new_callable=AsyncMock,
                return_value=(True, [], None),
            ),
            patch("agent.service.agent_service.fetch_app_groups", new_callable=AsyncMock, return_value=[]),
        ):
            # Startup WS attempt fails with 403 -> _auth_failed=True
            await service._ensure_ws_client(token_box["token"])
            assert service.ws_client is not None
            await asyncio.wait_for(service.ws_client._task, timeout=2.0)
            assert service.ws_client._auth_failed is True

            # Heartbeat polling fallback STILL delivers lock command while WS is down!
            t0 = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)
            mock_hb.return_value = HeartbeatResult(
                success=True,
                server_time=t0.isoformat(),
                policy_version=1,
                policy_updated=False,
                commands=[{"id": "cmd-poll-lock", "command_type": "lock", "parameters": {"message": "Khóa qua poll"}}],
            )
            service.policy = parse_policy(_make_policy_dict(version=1))
            await service.sync_with_backend(t0, force=True)
            assert service.command_state.is_locked is True
            mock_ack.assert_awaited_once_with(http_client, "expired-tok", "cmd-poll-lock")

            # Same expired token passed to _ensure_ws_client does NOT spin/reconnect
            await service._ensure_ws_client("expired-tok")
            assert ws_seen_tokens == ["Bearer expired-tok"]

            # Now simulate heartbeat refreshing the token in storage during send_heartbeat!
            async def _hb_rotates_token(*args, **kwargs):
                token_box["token"] = "rotated-good-tok"
                return HeartbeatResult(
                    success=True,
                    server_time=(t0 + timedelta(minutes=1)).isoformat(),
                    policy_version=1,
                    policy_updated=False,
                    commands=[],
                )

            mock_hb.side_effect = _hb_rotates_token
            await service.sync_with_backend(t0 + timedelta(minutes=1), force=True)
            await asyncio.wait_for(ws_recovered.wait(), timeout=2.0)
            assert service.ws_client._auth_failed is False
            assert ws_seen_tokens == ["Bearer expired-tok", "Bearer rotated-good-tok"]
            await service._stop_ws_client()
    finally:
        store.close()


# ===========================================================================
# 5. M6 Time Sync & Clock Manipulation Immunity Tests
# ===========================================================================


def test_m6_time_sync_clock_rollback_forward_anchor_and_quota_immunity(tmp_path, monkeypatch):
    """Verify server time anchor, rollback/forward detection, monotonic elapsed, and quota immunity."""
    from agent.storage.event_store import EventStore

    fake_mono = {"t": 5000.0}
    monkeypatch.setattr("time.monotonic", lambda: fake_mono["t"])

    # Direct MonotonicClock unit checks: anchor, offset, forward jump, backward rollback
    clock = MonotonicClock()
    server_t0 = datetime(2026, 12, 28, 10, 0, 0, tzinfo=timezone.utc)
    clock.anchor_server_time("2026-12-28T10:00:00Z")
    assert clock.has_anchor() is True

    fake_mono["t"] += 15.0
    assert clock.now_wall() == server_t0 + timedelta(seconds=15)
    assert clock.detect_anomaly(server_t0 + timedelta(seconds=20)) is None

    # System clock rolled BACKWARD by 2 hours (-7200s)
    rollback_anomaly = clock.detect_anomaly(server_t0 - timedelta(hours=2))
    assert rollback_anomaly is not None and "backward" in rollback_anomaly

    # System clock jumped FORWARD by 3 hours (+10800s)
    forward_anomaly = clock.detect_anomaly(server_t0 + timedelta(hours=3))
    assert forward_anomaly is not None and "forward" in forward_anomaly

    # End-to-end quota immunity inside AgentService under system clock rollback & forward jump
    store = EventStore(str(tmp_path / "m6_clock.sqlite3"), device_id="dev_1", child_id="child_1")
    terminated: List[int] = []
    controller = ProcessController(
        protected_pids={1},
        process_enumerator=lambda: [ProcessInfo(pid=6001, name="game.exe", exe=r"C:\Games\game.exe")],
        terminator=lambda pid: (terminated.append(pid) or True, None),
        dry_run=False,
    )
    service = AgentService(
        store=store,
        activity_source=_StaticActivitySource(ActivitySample("active", "game.exe", 0)),
        poll_seconds=30,
        process_controller=controller,
    )
    # 1 minute (60s) weekday quota + 60s grace = enforcement at 120s of monotonic usage
    service.policy = parse_policy(_make_policy_dict(weekday_limit_min=1, timezone_name="UTC"))
    service._clock.anchor_server_time("2026-12-28T10:00:00Z")

    try:
        t_start = datetime(2026, 12, 28, 10, 0, 15, tzinfo=timezone.utc)
        service.poll_once(t_start)

        # Child rolls system wall clock BACKWARD by 1 hour while 40s of real monotonic time passes!
        fake_mono["t"] += 40.0
        tampered_back = t_start - timedelta(hours=1)
        service.poll_once(tampered_back)
        # Monotonic elapsed (40s <= poll_seconds*2=60s) is still recorded accurately!
        assert store.daily_usage_seconds(t_start.date()) == 40
        anomalies = [e for e in store.pending_events() if e["type"] == "system_clock_anomaly"]
        assert len(anomalies) == 1
        assert "backward" in anomalies[0]["anomaly"]

        # Child jumps system wall clock FORWARD by 4 hours while 40s of real monotonic time passes!
        fake_mono["t"] += 40.0
        tampered_fwd = t_start + timedelta(hours=4)
        service.poll_once(tampered_fwd)
        assert store.daily_usage_seconds(t_start.date()) == 80  # 40 + 40 monotonic seconds (never 4h!)

        # Another 40s monotonic passes -> 120s total (60s quota + 60s grace) -> enforced despite tampered clock!
        fake_mono["t"] += 40.0
        service.poll_once(tampered_fwd - timedelta(minutes=30))
        assert store.daily_usage_seconds(t_start.date()) == 120
        assert terminated == [6001]
    finally:
        store.close()


# ===========================================================================
# 6. M5 Fault Tolerance (Offline Outbox, Cached Policy, Restart Recovery)
# ===========================================================================


@pytest.mark.asyncio
async def test_m5_fault_tolerance_offline_outbox_cached_policy_and_restart_recovery(tmp_path):
    """Verify offline SQLite outbox, cached policy enforcement while backend down, and restart recovery."""
    from agent.storage.event_store import EventStore

    db_file = str(tmp_path / "m5_fault.sqlite3")
    t0 = datetime(2026, 12, 28, 9, 0, tzinfo=timezone.utc)

    # Phase 1: Populate signed/cached policy, usage, paused state, and offline events while backend is DOWN
    store1 = EventStore(db_file, device_id="dev_m5", child_id="child_audit_1")
    policy_dict = _make_policy_dict(
        policy_id="pol_m5_cached",
        version=3,
        weekday_limit_min=45,
        app_rules=[
            {
                "id": "r_block",
                "name": "BlockedGame",
                "process_name": "blocked_offline.exe",
                "group": "games",
                "blocked": True,
            }
        ],
        blocked_domains=["bad-offline.com"],
    )
    parsed_pol = parse_policy(policy_dict)
    store1.save_policy(parsed_pol.to_dict(), t0, policy_version=parsed_pol.version)
    store1.record_usage(t0.date(), "chrome.exe", 600, t0)

    failing_http = MagicMock(spec=HTTPClient)
    failing_http.__aenter__ = AsyncMock(return_value=failing_http)
    failing_http.__aexit__ = AsyncMock(return_value=None)
    failing_http.post = AsyncMock(side_effect=AgentConnectionError("Backend unreachable"))

    terminated_offline: List[int] = []
    pc1 = ProcessController(
        protected_pids={1},
        process_enumerator=lambda: [ProcessInfo(pid=7100, name="blocked_offline.exe")],
        terminator=lambda pid: (terminated_offline.append(pid) or True, None),
        dry_run=False,
    )
    dns_filter1 = DNSPolicyFilter()

    # Failing PolicySource simulates HTTP policy endpoint also unreachable
    broken_source = PolicySource(api_url="http://127.0.0.1:1/unreachable-policy")
    service1 = AgentService(
        store=store1,
        activity_source=_StaticActivitySource(ActivitySample("active", "blocked_offline.exe", 0)),
        policy_source=broken_source,
        config=_make_dev_config(),
        http_client=failing_http,
        device_token_provider=lambda: "tok-m5",
        process_controller=pc1,
        dns_filter=dns_filter1,
    )

    # Cached policy was loaded automatically from SQLite on init and applied to DNS filter!
    assert service1.policy is not None
    assert service1.policy.policy_id == "pol_m5_cached"
    assert dns_filter1.evaluate("sub.bad-offline.com").action == "block"

    # Run cycle while backend is completely unreachable
    hb_offline = await service1.sync_with_backend(t0, force=True)
    assert hb_offline is not None and hb_offline.success is False
    assert service1.backend_online is False

    service1.poll_once(t0 + timedelta(seconds=10))
    # Offline enforcement STILL terminated blocked_offline.exe using cached policy!
    assert terminated_offline == [7100]
    service1.record_dns_event("blocked_domain", "bad-offline.com", {"reason": "blocked_domain_rule"}, now=t0)

    # Attempt event upload while offline -> events remain safely queued in SQLite outbox
    synced_while_down = await service1.upload_events_to_backend(t0 + timedelta(seconds=15))
    assert synced_while_down == 0
    # Also persist a pause state before restart to verify agent_state recovery
    future_pause = datetime.now(timezone.utc) + timedelta(hours=1)
    service1._persist_pause_state(future_pause)
    pending_before_restart = store1.pending_events(limit=100)
    assert len(pending_before_restart) >= 3
    assert any(e["type"] == "blocked_app" for e in pending_before_restart)
    assert any(e["type"] == "blocked_domain" for e in pending_before_restart)
    store1.close()

    # Phase 2: Simulate full Agent process restart against the same SQLite DB, then network recovery!
    store2 = EventStore(db_file, device_id="dev_m5", child_id="child_audit_1")
    recovered_http = MagicMock(spec=HTTPClient)
    recovered_http.__aenter__ = AsyncMock(return_value=recovered_http)
    recovered_http.__aexit__ = AsyncMock(return_value=None)
    uploaded_payloads: List[Dict[str, Any]] = []

    async def _ok_post(endpoint: str, json_data: Dict[str, Any], **kwargs):
        if endpoint == "/events":
            uploaded_payloads.append(json_data)
            return {"id": f"ev_{len(uploaded_payloads)}"}
        return {}

    recovered_http.post = AsyncMock(side_effect=_ok_post)
    dns_filter2 = DNSPolicyFilter()
    service2 = AgentService(
        store=store2,
        activity_source=_StaticActivitySource(ActivitySample("active", "chrome.exe", 0)),
        config=_make_dev_config(),
        http_client=recovered_http,
        device_token_provider=lambda: "tok-m5",
        dns_filter=dns_filter2,
    )

    try:
        # Verify cached policy, daily usage, DNS rules, pause state, and unsynced outbox survived restart
        assert service2.policy is not None
        assert service2.policy.policy_id == "pol_m5_cached"
        assert store2.daily_usage_seconds(t0.date()) == 600
        assert dns_filter2.evaluate("bad-offline.com").action == "block"
        assert service2.command_state.paused_until == future_pause
        assert len(store2.pending_events(limit=100)) == len(pending_before_restart)

        # Network recovers -> outbox flushes cleanly to backend and marks all events synced!
        synced_count = await service2.upload_events_to_backend(t0 + timedelta(minutes=2))
        assert synced_count > 0
        assert store2.pending_events(limit=100) == []
        uploaded_types = {p["type"] for p in uploaded_payloads}
        assert "blocked_app" in uploaded_types
        assert "blocked_domain" in uploaded_types
    finally:
        store2.close()
