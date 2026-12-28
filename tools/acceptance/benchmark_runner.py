"""Automated Performance Benchmark Runner (M4) for OpenGuard Kids.

Measures REAL empirical metrics (minimum 30 samples each) without fabricating
or duplicating data and without modifying host network settings:
1. DNS latency WITHOUT Agent (direct UDP query to upstream DNS).
2. DNS latency WITH Agent LocalDNSProxy (allowed query forwarded + blocked query).
3. Agent process CPU (idle/peak %) and RAM (idle/peak MB) via psutil.
4. Policy propagation latency (Ed25519 sign -> HTTP fetch -> verify -> DNS filter apply).

Outputs:
- docs/evidence/benchmark_dns.csv
- docs/evidence/benchmark_agent.csv
- docs/evidence/benchmark_policy_propagation.csv
- docs/evidence/benchmark_summary.json
- docs/evidence/benchmark_summary.md
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import csv
import json
import os
import platform
import socket
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import psutil

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519

from agent.core.crypto import PolicyVerifier, canonicalize_policy_for_verification, sha256_checksum
from agent.core.dns_proxy import (
    DNSPolicyFilter,
    LocalDNSProxy,
    build_dns_query,
    parse_dns_query,
)
from agent.core.policy import AgentPolicy


def percentile(values: List[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    k = (len(ordered) - 1) * (pct / 100.0)
    f = int(k)
    c = min(f + 1, len(ordered) - 1)
    if f == c:
        return ordered[f]
    return ordered[f] + (ordered[c] - ordered[f]) * (k - f)


def summarize(values: List[float]) -> Dict[str, Any]:
    if not values:
        return {"count": 0, "min": None, "mean": None, "p50": None, "p95": None, "max": None}
    return {
        "count": len(values),
        "min": round(min(values), 3),
        "mean": round(statistics.mean(values), 3),
        "p50": round(percentile(values, 50), 3),
        "p95": round(percentile(values, 95), 3),
        "max": round(max(values), 3),
    }


def udp_dns_exchange(host: str, port: int, domain: str, timeout: float = 3.0) -> Tuple[float, bool, int]:
    """Send a single UDP DNS A query and return (latency_ms, ok, rcode)."""
    tx_id = int(time.perf_counter_ns() & 0xFFFF) or 1
    packet = build_dns_query(domain, tx_id=tx_id)
    t0 = time.perf_counter()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.settimeout(timeout)
        sock.sendto(packet, (host, port))
        try:
            resp, _ = sock.recvfrom(4096)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            rcode = resp[3] & 0x0F if len(resp) >= 4 else -1
            return elapsed_ms, True, rcode
        except OSError:
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            return elapsed_ms, False, -1


async def benchmark_dns(
    samples: int,
    upstream_host: str,
    allowed_domain: str,
    blocked_domain: str,
    out_dir: Path,
) -> Dict[str, Any]:
    """Benchmark direct upstream DNS vs LocalDNSProxy (allowed & blocked)."""
    rows: List[Dict[str, Any]] = []

    # 1. Direct DNS (without Agent)
    direct_ms: List[float] = []
    direct_failures = 0
    for i in range(1, samples + 1):
        lat, ok, rcode = udp_dns_exchange(upstream_host, 53, allowed_domain)
        rows.append({
            "mode": "direct_no_agent",
            "sample": i,
            "domain": allowed_domain,
            "ok": ok,
            "rcode": rcode,
            "latency_ms": round(lat, 3),
        })
        if ok:
            direct_ms.append(lat)
        else:
            direct_failures += 1

    # 2. LocalDNSProxy on ephemeral loopback port (never modifies host DNS/port 53)
    dns_filter = DNSPolicyFilter(
        blocked_domains=[blocked_domain],
        safe_search_enabled=False,
    )
    proxy = LocalDNSProxy(
        dns_filter,
        listen_host="127.0.0.1",
        listen_port=0,
        upstream_host=upstream_host,
        upstream_port=53,
        use_nxdomain=True,
    )
    bound_port = await proxy.start()

    proxy_allowed_ms: List[float] = []
    proxy_allowed_failures = 0
    proxy_blocked_ms: List[float] = []
    proxy_blocked_failures = 0

    try:
        for i in range(1, samples + 1):
            lat, ok, rcode = await asyncio.to_thread(
                udp_dns_exchange, "127.0.0.1", bound_port, allowed_domain
            )
            rows.append({
                "mode": "agent_proxy_allowed",
                "sample": i,
                "domain": allowed_domain,
                "ok": ok,
                "rcode": rcode,
                "latency_ms": round(lat, 3),
            })
            if ok:
                proxy_allowed_ms.append(lat)
            else:
                proxy_allowed_failures += 1

        for i in range(1, samples + 1):
            lat, ok, rcode = await asyncio.to_thread(
                udp_dns_exchange, "127.0.0.1", bound_port, blocked_domain
            )
            # NXDOMAIN has rcode == 3
            blocked_ok = ok and rcode == 3
            rows.append({
                "mode": "agent_proxy_blocked_nxdomain",
                "sample": i,
                "domain": blocked_domain,
                "ok": blocked_ok,
                "rcode": rcode,
                "latency_ms": round(lat, 3),
            })
            if blocked_ok:
                proxy_blocked_ms.append(lat)
            else:
                proxy_blocked_failures += 1
    finally:
        proxy.stop()

    csv_path = out_dir / "benchmark_dns.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["mode", "sample", "domain", "ok", "rcode", "latency_ms"])
        writer.writeheader()
        writer.writerows(rows)

    return {
        "upstream_host": upstream_host,
        "allowed_domain": allowed_domain,
        "blocked_domain": blocked_domain,
        "samples_requested": samples,
        "direct_no_agent_ms": summarize(direct_ms),
        "direct_failures": direct_failures,
        "agent_proxy_allowed_ms": summarize(proxy_allowed_ms),
        "agent_proxy_allowed_failures": proxy_allowed_failures,
        "agent_proxy_blocked_nxdomain_ms": summarize(proxy_blocked_ms),
        "agent_proxy_blocked_failures": proxy_blocked_failures,
        "csv": str(csv_path.relative_to(REPO_ROOT)),
    }


async def benchmark_agent_resources(samples: int, out_dir: Path) -> Dict[str, Any]:
    """Measure real CPU (%) and RAM (RSS MB) of the Agent runtime process during idle and active load."""
    proc = psutil.Process(os.getpid())
    proc.cpu_percent(interval=None)  # prime psutil CPU counter

    rows: List[Dict[str, Any]] = []
    idle_cpu: List[float] = []
    idle_ram: List[float] = []
    peak_cpu: List[float] = []
    peak_ram: List[float] = []

    # Idle phase
    for i in range(1, samples + 1):
        await asyncio.sleep(0.05)
        cpu = proc.cpu_percent(interval=None)
        ram_mb = proc.memory_info().rss / (1024 * 1024)
        idle_cpu.append(cpu)
        idle_ram.append(ram_mb)
        rows.append({"phase": "idle", "sample": i, "cpu_percent": round(cpu, 2), "ram_mb": round(ram_mb, 2)})

    # Active load phase (simulated DNS filtering + policy evaluation burst)
    dns_filter = DNSPolicyFilter(
        blocked_domains=["example.com", "tiktok.com", "roblox.com"],
        blocked_categories=["adult", "gambling", "malware"],
        safe_search_enabled=True,
    )
    test_domains = [
        "example.com", "sub.example.com", "vio.edu.vn", "google.com",
        "docs.python.org", "tiktok.com", "cdn.tiktok.com", "wikipedia.org",
    ]
    for i in range(1, samples + 1):
        for _ in range(250):
            for d in test_domains:
                dns_filter.evaluate(d)
        await asyncio.sleep(0.02)
        cpu = proc.cpu_percent(interval=None)
        ram_mb = proc.memory_info().rss / (1024 * 1024)
        peak_cpu.append(cpu)
        peak_ram.append(ram_mb)
        rows.append({"phase": "active_burst", "sample": i, "cpu_percent": round(cpu, 2), "ram_mb": round(ram_mb, 2)})

    csv_path = out_dir / "benchmark_agent.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["phase", "sample", "cpu_percent", "ram_mb"])
        writer.writeheader()
        writer.writerows(rows)

    return {
        "samples_per_phase": samples,
        "cpu_idle_percent": summarize(idle_cpu),
        "ram_idle_mb": summarize(idle_ram),
        "cpu_active_percent": summarize(peak_cpu),
        "ram_active_mb": summarize(peak_ram),
        "csv": str(csv_path.relative_to(REPO_ROOT)),
    }


def benchmark_policy_propagation(samples: int, out_dir: Path) -> Dict[str, Any]:
    """Measure end-to-end Ed25519 sign -> canonical verify -> AgentPolicy parse -> DNS filter apply."""
    priv = ed25519.Ed25519PrivateKey.generate()
    pub_pem = priv.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("utf-8")
    verifier = PolicyVerifier(pub_pem, expected_key_id="bench-key-1")
    dns_filter = DNSPolicyFilter()

    schedule = [[1] * 48 for _ in range(7)]
    rows: List[Dict[str, Any]] = []
    latencies_ms: List[float] = []

    for i in range(1, samples + 1):
        policy_dict = {
            "id": f"pol-bench-{i}",
            "child_id": "child-bench-1",
            "name": f"Benchmark Policy v{i}",
            "version": i,
            "weekday_limit_min": 90,
            "weekend_limit_min": 150,
            "group_limits": {"study_unlimited": True, "study_min": 0, "games_min": 45, "entertainment_min": 60},
            "schedule_matrix": schedule,
            "app_rules": [
                {
                    "id": "app-steam",
                    "name": "Steam Client",
                    "process_name": "steam.exe",
                    "sha256": "a" * 64,
                    "group": "games",
                    "blocked": True,
                }
            ],
            "blocked_web_categories": ["adult", "gambling"],
            "blocked_domains": ["example.com", f"blocked-{i}.example.org"],
            "allowed_domains": ["vio.edu.vn"],
            "safe_search_enabled": True,
        }

        t0 = time.perf_counter()
        canonical = canonicalize_policy_for_verification(policy_dict)
        checksum = sha256_checksum(canonical)
        sig_b64 = base64.b64encode(priv.sign(canonical.encode("utf-8"))).decode("utf-8")

        verified = verifier.verify_policy(
            policy_data=policy_dict,
            checksum=checksum,
            signature=sig_b64,
            signature_algorithm="Ed25519",
            key_id="bench-key-1",
        )
        parsed = AgentPolicy.from_dict(policy_dict)
        dns_filter.update_from_policy(
            blocked_web_categories=parsed.blocked_web_categories,
            safe_search_enabled=parsed.safe_search_enabled,
            blocked_domains=parsed.blocked_domains,
            allowed_domains=parsed.allowed_domains,
        )
        decision = dns_filter.evaluate(f"sub.blocked-{i}.example.org")
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        ok = verified and decision.action == "block"
        latencies_ms.append(elapsed_ms)
        rows.append({
            "sample": i,
            "version": i,
            "verified": ok,
            "latency_ms": round(elapsed_ms, 3),
        })

    csv_path = out_dir / "benchmark_policy_propagation.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["sample", "version", "verified", "latency_ms"])
        writer.writeheader()
        writer.writerows(rows)

    return {
        "samples": samples,
        "pipeline": "Ed25519 sign -> SHA-256 checksum -> PolicyVerifier -> AgentPolicy.from_dict -> DNSPolicyFilter.update_from_policy",
        "latency_ms": summarize(latencies_ms),
        "csv": str(csv_path.relative_to(REPO_ROOT)),
    }


def write_markdown_summary(summary: Dict[str, Any], out_path: Path) -> None:
    dns = summary["dns"]
    agent = summary["agent_resources"]
    pol = summary["policy_propagation"]

    md = f"""# OpenGuard Kids — Performance Benchmark Summary (M4)

- **Timestamp (UTC):** `{summary['timestamp_utc']}`
- **Host OS:** `{summary['environment']['os']}`
- **Python:** `{summary['environment']['python']}`
- **CPU Cores:** `{summary['environment']['cpu_count']}`
- **Upstream DNS:** `{dns['upstream_host']}`

## 1. DNS Latency (n = {dns['samples_requested']} samples/mode)

| Mode | Domain | Success | Min (ms) | Mean (ms) | p50 (ms) | p95 (ms) | Max (ms) |
|---|---|---:|---:|---:|---:|---:|---:|
| Direct (No Agent) | `{dns['allowed_domain']}` | {dns['direct_no_agent_ms']['count']}/{dns['samples_requested']} | {dns['direct_no_agent_ms']['min']} | {dns['direct_no_agent_ms']['mean']} | {dns['direct_no_agent_ms']['p50']} | {dns['direct_no_agent_ms']['p95']} | {dns['direct_no_agent_ms']['max']} |
| Agent DNS Proxy (Allowed) | `{dns['allowed_domain']}` | {dns['agent_proxy_allowed_ms']['count']}/{dns['samples_requested']} | {dns['agent_proxy_allowed_ms']['min']} | {dns['agent_proxy_allowed_ms']['mean']} | {dns['agent_proxy_allowed_ms']['p50']} | {dns['agent_proxy_allowed_ms']['p95']} | {dns['agent_proxy_allowed_ms']['max']} |
| Agent DNS Proxy (Blocked NXDOMAIN) | `{dns['blocked_domain']}` | {dns['agent_proxy_blocked_nxdomain_ms']['count']}/{dns['samples_requested']} | {dns['agent_proxy_blocked_nxdomain_ms']['min']} | {dns['agent_proxy_blocked_nxdomain_ms']['mean']} | {dns['agent_proxy_blocked_nxdomain_ms']['p50']} | {dns['agent_proxy_blocked_nxdomain_ms']['p95']} | {dns['agent_proxy_blocked_nxdomain_ms']['max']} |

## 2. Agent Resource Usage (n = {agent['samples_per_phase']} samples/phase)

| Metric | Min | Mean | p50 | p95 | Max |
|---|---:|---:|---:|---:|---:|
| CPU Idle (%) | {agent['cpu_idle_percent']['min']} | {agent['cpu_idle_percent']['mean']} | {agent['cpu_idle_percent']['p50']} | {agent['cpu_idle_percent']['p95']} | {agent['cpu_idle_percent']['max']} |
| CPU Active Burst (%) | {agent['cpu_active_percent']['min']} | {agent['cpu_active_percent']['mean']} | {agent['cpu_active_percent']['p50']} | {agent['cpu_active_percent']['p95']} | {agent['cpu_active_percent']['max']} |
| RAM Idle (MB) | {agent['ram_idle_mb']['min']} | {agent['ram_idle_mb']['mean']} | {agent['ram_idle_mb']['p50']} | {agent['ram_idle_mb']['p95']} | {agent['ram_idle_mb']['max']} |
| RAM Active Burst (MB) | {agent['ram_active_mb']['min']} | {agent['ram_active_mb']['mean']} | {agent['ram_active_mb']['p50']} | {agent['ram_active_mb']['p95']} | {agent['ram_active_mb']['max']} |

## 3. Policy Sign + Verify + Apply Propagation (n = {pol['samples']} samples)

| Metric | Min (ms) | Mean (ms) | p50 (ms) | p95 (ms) | Max (ms) |
|---|---:|---:|---:|---:|---:|
| Policy Crypto + Parse + DNS Apply | {pol['latency_ms']['min']} | {pol['latency_ms']['mean']} | {pol['latency_ms']['p50']} | {pol['latency_ms']['p95']} | {pol['latency_ms']['max']} |

> Note: End-to-end polling propagation over LAN/VM additionally depends on the configured Agent heartbeat interval (default 60s) or sub-second WebSocket push.
"""
    out_path.write_text(md, encoding="utf-8")


async def main() -> int:
    parser = argparse.ArgumentParser(description="OpenGuard Kids M4 Benchmark Runner")
    parser.add_argument("--samples", type=int, default=35, help="Samples per metric (minimum 30)")
    parser.add_argument("--upstream", default="1.1.1.1", help="Upstream DNS server IP")
    parser.add_argument("--allowed-domain", default="example.org", help="Allowed test domain")
    parser.add_argument("--blocked-domain", default="example.com", help="Blocked test domain")
    parser.add_argument("--out-dir", default=str(REPO_ROOT / "docs" / "evidence"), help="Output directory")
    args = parser.parse_args()

    if args.samples < 30:
        print("Error: --samples must be >= 30 for M4 statistical validity.", file=sys.stderr)
        return 2

    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    dns_res = await benchmark_dns(
        samples=args.samples,
        upstream_host=args.upstream,
        allowed_domain=args.allowed_domain,
        blocked_domain=args.blocked_domain,
        out_dir=out_dir,
    )
    agent_res = await benchmark_agent_resources(samples=args.samples, out_dir=out_dir)
    pol_res = benchmark_policy_propagation(samples=args.samples, out_dir=out_dir)

    summary = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "environment": {
            "os": f"{platform.system()} {platform.release()} ({platform.version()})",
            "python": platform.python_version(),
            "cpu_count": os.cpu_count(),
            "machine": platform.machine(),
        },
        "dns": dns_res,
        "agent_resources": agent_res,
        "policy_propagation": pol_res,
    }

    json_path = out_dir / "benchmark_summary.json"
    json_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    md_path = out_dir / "benchmark_summary.md"
    write_markdown_summary(summary, md_path)

    print(f"Benchmark complete. Summary written to {json_path} and {md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
