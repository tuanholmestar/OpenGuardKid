"""Unit & local UDP integration tests for TV1 Local DNS Proxy."""

import asyncio
import json
import socket
import struct
import subprocess

import pytest

from agent.core.dns_proxy import (
    DEFAULT_UPSTREAM_DNS,
    DNSPolicyFilter,
    LocalDNSProxy,
    QTYPE_A,
    WindowsDNSConfigurator,
    build_a_record_response,
    build_dns_query,
    flush_dns_cache,
    is_loopback_or_self_upstream,
    parse_dns_query,
    parse_netsh_dns_output,
    resolve_safe_upstream,
    sanitize_domain,
)


def test_sanitize_domain_strips_scheme_path_and_query_for_nt2_privacy():
    assert sanitize_domain("https://Sub.Example.COM:443/path/to/page?token=secret#frag") == "sub.example.com"
    assert sanitize_domain("GOOGLE.COM.") == "google.com"


def test_dns_query_build_and_parse_roundtrip():
    pkt = build_dns_query("www.roblox.com", qtype=QTYPE_A, tx_id=0xABCD)
    parsed = parse_dns_query(pkt)

    assert parsed is not None
    assert parsed.tx_id == 0xABCD
    assert parsed.domain == "www.roblox.com"
    assert parsed.qtype == QTYPE_A


def test_nt6_mandatory_allowlist_overrides_category_and_custom_blocks():
    dns_filter = DNSPolicyFilter(
        blocked_categories=["adult", "gaming", "social"],
        blocked_domains=["edu.vn", "tongdai111.vn", "sosvietnam.org"],
        safe_search_enabled=True,
    )

    assert dns_filter.evaluate("portal.hcmus.edu.vn").action == "allow"
    assert dns_filter.evaluate("portal.hcmus.edu.vn").reason == "nt6_allowlist"
    assert dns_filter.evaluate("tongdai111.vn").action == "allow"
    assert dns_filter.evaluate("sosvietnam.org").action == "allow"


def test_category_blocking_and_subdomain_matching():
    dns_filter = DNSPolicyFilter(
        blocked_categories=["gaming", "adult"],
        safe_search_enabled=True,
    )

    dec_game = dns_filter.evaluate("play.roblox.com")
    assert dec_game.action == "block"
    assert dec_game.reason == "blocked_category:gaming"

    dec_safe = dns_filter.evaluate("www.google.com")
    assert dec_safe.action == "safesearch"
    assert dec_safe.redirect_ip == "216.239.38.120"

    dec_ok = dns_filter.evaluate("wikipedia.org")
    assert dec_ok.action == "allow"


@pytest.mark.asyncio
async def test_local_dns_proxy_udp_block_safesearch_and_forward():
    events = []
    dns_filter = DNSPolicyFilter(
        blocked_categories=["gaming"],
        safe_search_enabled=True,
    )

    def _mock_upstream(packet: bytes) -> bytes:
        q = parse_dns_query(packet)
        assert q is not None
        return build_a_record_response(packet, q, "93.184.216.34")

    proxy = LocalDNSProxy(
        dns_filter,
        listen_host="127.0.0.1",
        listen_port=0,
        on_event=lambda etype, domain, details: events.append((etype, domain, details)),
        upstream_forwarder=_mock_upstream,
    )

    port = await proxy.start()
    try:
        def _query_udp(packet: bytes) -> bytes:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.settimeout(2.0)
                sock.sendto(packet, ("127.0.0.1", port))
                data, _ = sock.recvfrom(4096)
                return data

        # 1. Blocked domain -> sinkhole 0.0.0.0
        resp_blocked = await asyncio.to_thread(
            _query_udp, build_dns_query("www.roblox.com", tx_id=0x1001)
        )
        assert struct.unpack("!H", resp_blocked[:2])[0] == 0x1001
        assert socket.inet_ntoa(resp_blocked[-4:]) == "0.0.0.0"

        # 2. SafeSearch domain -> Google SafeSearch VIP
        resp_safe = await asyncio.to_thread(
            _query_udp, build_dns_query("www.google.com", tx_id=0x1002)
        )
        assert struct.unpack("!H", resp_safe[:2])[0] == 0x1002
        assert socket.inet_ntoa(resp_safe[-4:]) == "216.239.38.120"

        # 3. Allowed domain -> forwarded to mock upstream
        resp_ok = await asyncio.to_thread(
            _query_udp, build_dns_query("example.com", tx_id=0x1003)
        )
        assert struct.unpack("!H", resp_ok[:2])[0] == 0x1003
        assert socket.inet_ntoa(resp_ok[-4:]) == "93.184.216.34"

        assert any(e[0] == "blocked_domain" and e[1] == "www.roblox.com" for e in events)
        assert any(e[0] == "domain_query" and e[1] == "example.com" for e in events)
    finally:
        proxy.stop()


@pytest.mark.parametrize(
    "unsafe_upstream",
    [
        "127.0.0.1",
        "127.0.0.53",
        "::1",
        "[::1]",
        "localhost",
        "sub.localhost",
        "0.0.0.0",
        "::",
        "::ffff:127.0.0.1",
        "",
    ],
)
def test_local_dns_proxy_refuses_loopback_and_self_upstream(unsafe_upstream):
    dns_filter = DNSPolicyFilter()
    assert is_loopback_or_self_upstream(unsafe_upstream) is True

    with pytest.raises(ValueError, match="loopback/self"):
        LocalDNSProxy(dns_filter, upstream_host=unsafe_upstream)

    assert resolve_safe_upstream(unsafe_upstream) == DEFAULT_UPSTREAM_DNS


def test_local_dns_proxy_refuses_matching_listen_host_and_port():
    dns_filter = DNSPolicyFilter()
    with pytest.raises(ValueError, match="loopback/self"):
        LocalDNSProxy(
            dns_filter,
            listen_host="192.168.1.50",
            listen_port=53,
            upstream_host="192.168.1.50",
            upstream_port=53,
        )

    # Valid external resolver is accepted
    proxy = LocalDNSProxy(dns_filter, upstream_host="8.8.8.8")
    assert proxy.upstream_host == "8.8.8.8"
    assert resolve_safe_upstream("8.8.8.8") == "8.8.8.8"


def test_parse_netsh_dns_output_ipv4_ipv6_dhcp_static_and_loopback_guard():
    dhcp_out = """
Configuration for interface "Ethernet"
    DNS servers configured through DHCP:  192.168.1.1
    Register with which suffix:           Primary only
"""
    is_dhcp, servers = parse_netsh_dns_output(dhcp_out, family=4)
    assert is_dhcp is True
    assert servers == ["192.168.1.1"]

    static_out = """
Configuration for interface "Ethernet"
    Statically Configured DNS Servers:    8.8.8.8
                                          8.8.4.4
    Register with which suffix:           Primary only
"""
    is_dhcp, servers = parse_netsh_dns_output(static_out, family=4)
    assert is_dhcp is False
    assert servers == ["8.8.8.8", "8.8.4.4"]

    v6_static_out = """
Configuration for interface "Ethernet"
    Statically Configured DNS Servers:    2001:4860:4860::8888
                                          2001:4860:4860::8844
    Register with which suffix:           Primary only
"""
    is_dhcp6, servers6 = parse_netsh_dns_output(v6_static_out, family=6)
    assert is_dhcp6 is False
    assert servers6 == ["2001:4860:4860::8888", "2001:4860:4860::8844"]

    # If adapter already had only loopback 127.0.0.1, never back up loopback as original DNS
    loopback_only_out = """
Configuration for interface "Ethernet"
    Statically Configured DNS Servers:    127.0.0.1
    Register with which suffix:           Primary only
"""
    is_dhcp_lb, servers_lb = parse_netsh_dns_output(loopback_only_out, family=4)
    assert is_dhcp_lb is True
    assert servers_lb == []


def test_windows_dns_configurator_backup_enable_and_restore_static_and_dhcp(tmp_path):
    backup_file = tmp_path / "dns_backup.json"
    executed = []

    def _runner(cmd):
        executed.append(cmd)
        if cmd[:5] == ["netsh", "interface", "ipv4", "show", "dnsservers"]:
            return subprocess.CompletedProcess(
                cmd,
                0,
                stdout=(
                    'Configuration for interface "Ethernet"\n'
                    "    Statically Configured DNS Servers:    8.8.8.8\n"
                    "                                          1.1.1.1\n"
                    "    Register with which suffix:           Primary only\n"
                ),
                stderr="",
            )
        if cmd[:5] == ["netsh", "interface", "ipv6", "show", "dnsservers"]:
            return subprocess.CompletedProcess(
                cmd,
                0,
                stdout=(
                    'Configuration for interface "Ethernet"\n'
                    "    DNS servers configured through DHCP:  None\n"
                ),
                stderr="",
            )
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    cfg = WindowsDNSConfigurator(
        interface_name="Ethernet",
        backup_path=backup_file,
        command_runner=_runner,
    )

    assert cfg.enable_local_dns("127.0.0.1") is True
    assert backup_file.exists()

    saved = json.loads(backup_file.read_text(encoding="utf-8"))
    assert saved["local_dns"] == "127.0.0.1"
    assert saved["adapters"] == [
        {
            "interface_name": "Ethernet",
            "ipv4_dhcp": False,
            "ipv4_servers": ["8.8.8.8", "1.1.1.1"],
            "ipv6_dhcp": True,
            "ipv6_servers": [],
        }
    ]
    assert ["ipconfig", "/flushdns"] in executed

    # Now restore from backup and verify exact static IPv4 + DHCP IPv6 restoration
    executed.clear()
    assert cfg.restore_from_backup() is True
    assert not backup_file.exists()
    assert [
        "netsh",
        "interface",
        "ipv4",
        "set",
        "dnsservers",
        "name=Ethernet",
        "source=static",
        "address=8.8.8.8",
        "register=primary",
        "validate=no",
    ] in executed
    assert [
        "netsh",
        "interface",
        "ipv4",
        "add",
        "dnsservers",
        "name=Ethernet",
        "address=1.1.1.1",
        "index=2",
        "validate=no",
    ] in executed
    assert [
        "netsh",
        "interface",
        "ipv6",
        "set",
        "dnsservers",
        "name=Ethernet",
        "source=dhcp",
    ] in executed
    assert ["ipconfig", "/flushdns"] in executed


def test_windows_dns_configurator_crash_recovery_preserves_original_backup(tmp_path):
    backup_file = tmp_path / "dns_backup.json"
    # Simulate an unclean prior crash that left dns_backup.json on disk
    backup_file.write_text(
        json.dumps(
            {
                "version": 1,
                "local_dns": "127.0.0.1",
                "adapters": [
                    {
                        "interface_name": "Wi-Fi",
                        "ipv4_dhcp": True,
                        "ipv4_servers": ["192.168.1.1"],
                        "ipv6_dhcp": True,
                        "ipv6_servers": [],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    executed = []

    def _runner(cmd):
        executed.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    cfg = WindowsDNSConfigurator(
        interface_name="Wi-Fi",
        backup_path=backup_file,
        command_runner=_runner,
    )

    assert cfg.has_stale_backup() is True
    # Calling backup_current_dns must NOT overwrite existing pre-crash backup
    preserved = cfg.backup_current_dns()
    assert len(preserved) == 1
    assert preserved[0].ipv4_dhcp is True
    assert preserved[0].ipv4_servers == ["192.168.1.1"]

    # Crash recovery restores original DHCP DNS and cleans up backup file
    assert cfg.recover_from_stale_backup() is True
    assert cfg.has_stale_backup() is False
    assert [
        "netsh",
        "interface",
        "ipv4",
        "set",
        "dnsservers",
        "name=Wi-Fi",
        "source=dhcp",
    ] in executed
    assert ["ipconfig", "/flushdns"] in executed


def test_windows_dns_configurator_corrupted_backup_falls_back_to_dhcp(tmp_path):
    backup_file = tmp_path / "dns_backup.json"
    backup_file.write_text("{corrupt-json", encoding="utf-8")

    executed = []

    def _runner(cmd):
        executed.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    cfg = WindowsDNSConfigurator(
        interface_name="Ethernet",
        backup_path=backup_file,
        command_runner=_runner,
    )

    assert cfg.recover_from_stale_backup() is True
    assert not backup_file.exists()
    assert [
        "netsh",
        "interface",
        "ipv4",
        "set",
        "dnsservers",
        "name=Ethernet",
        "source=dhcp",
    ] in executed


def test_flush_dns_cache_runner_and_test_noop():
    # Without custom runner under pytest, flush_dns_cache is a safe no-op
    assert flush_dns_cache() is False
    assert flush_dns_cache(dry_run=True) is True

    calls = []

    def _runner(cmd):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="Successfully flushed", stderr="")

    assert flush_dns_cache(runner=_runner) is True
    assert calls == [["ipconfig", "/flushdns"]]
