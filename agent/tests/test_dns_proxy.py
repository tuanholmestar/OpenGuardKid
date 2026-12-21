"""Unit & local UDP integration tests for TV1 Local DNS Proxy."""

import asyncio
import socket
import struct

import pytest

from agent.core.dns_proxy import (
    DNSPolicyFilter,
    LocalDNSProxy,
    QTYPE_A,
    build_a_record_response,
    build_dns_query,
    parse_dns_query,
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
