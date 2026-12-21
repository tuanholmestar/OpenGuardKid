"""Local DNS Proxy for category/domain filtering, NT6 allowlist protection, and SafeSearch.

Implements RFC 1035 DNS packet parsing & response building using Python stdlib only
(no external dependencies required). Logs domain-only events (privacy-first NT2).
"""

import asyncio
import socket
import struct
import subprocess
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, List, Optional, Set, Tuple
from urllib.parse import urlparse

from agent.core.logging import get_logger

logger = get_logger("dns_proxy")


# DNS Record Types
QTYPE_A = 1
QTYPE_AAAA = 28

# NT6 Mandatory Allowlist: education, child protection hotline 111, emergency/SOS.
# Domains in this list are NEVER blocked even if a broad category matches.
NT6_MANDATORY_ALLOWLIST: Tuple[str, ...] = (
    "localhost",
    "edu.vn",
    "gov.vn",
    "tongdai111.vn",
    "111.gov.vn",
    "sosvietnam.org",
    "childhelpline.org",
    "khanacademy.org",
    "olm.vn",
    "vio.edu.vn",
    "azota.vn",
    "hocmai.vn",
)

# Representative domain sets per policy web category.
CATEGORY_DOMAINS: Dict[str, Tuple[str, ...]] = {
    "adult": (
        "pornhub.com",
        "xvideos.com",
        "xnxx.com",
        "xhamster.com",
        "redtube.com",
        "onlyfans.com",
    ),
    "gambling": (
        "bet365.com",
        "1xbet.com",
        "888casino.com",
        "pokerstars.com",
        "w88.com",
        "fun88.com",
    ),
    "malware": (
        "malware.testing.google.test",
        "eicar.org",
    ),
    "phishing": (
        "phishing.testing.google.test",
    ),
    "social": (
        "facebook.com",
        "instagram.com",
        "tiktok.com",
        "twitter.com",
        "x.com",
        "snapchat.com",
        "reddit.com",
    ),
    "gaming": (
        "roblox.com",
        "steampowered.com",
        "store.steampowered.com",
        "epicgames.com",
        "garena.vn",
        "leagueoflegends.com",
    ),
    "video": (
        "youtube.com",
        "twitch.tv",
        "netflix.com",
    ),
}

# SafeSearch VIP mappings (official strict SafeSearch IPv4 endpoints)
SAFESEARCH_A_RECORDS: Dict[str, str] = {
    "www.google.com": "216.239.38.120",
    "google.com": "216.239.38.120",
    "www.google.com.vn": "216.239.38.120",
    "google.com.vn": "216.239.38.120",
    "www.bing.com": "204.79.197.220",
    "bing.com": "204.79.197.220",
    "duckduckgo.com": "52.149.246.39",
    "www.duckduckgo.com": "52.149.246.39",
    "www.youtube.com": "216.239.38.120",
    "m.youtube.com": "216.239.38.120",
}


def sanitize_domain(raw: str) -> str:
    """Normalize input to bare lowercase domain (NT2: no URL paths, schemes, or query strings)."""
    text = (raw or "").strip()
    if not text:
        return ""
    if "://" in text:
        parsed = urlparse(text)
        text = parsed.hostname or ""
    else:
        text = text.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
        if ":" in text and not text.startswith("["):
            text = text.split(":", 1)[0]
    return text.strip(".").lower()


def domain_matches(domain: str, rule_domain: str) -> bool:
    """Return True if `domain` equals `rule_domain` or is a subdomain of it."""
    d = sanitize_domain(domain)
    r = sanitize_domain(rule_domain)
    if not d or not r:
        return False
    return d == r or d.endswith("." + r)


@dataclass(frozen=True)
class DNSQuery:
    """Parsed DNS query header and first question."""

    tx_id: int
    domain: str
    qtype: int
    qclass: int
    question_end_offset: int


@dataclass(frozen=True)
class DNSDecision:
    """Filtering decision for a queried domain."""

    action: str  # "allow" | "block" | "safesearch"
    domain: str
    reason: str
    redirect_ip: Optional[str] = None


def parse_dns_query(packet: bytes) -> Optional[DNSQuery]:
    """Parse an RFC 1035 DNS query packet and extract the first question."""
    if len(packet) < 12:
        return None
    tx_id, flags, qdcount, _ancount, _nscount, _arcount = struct.unpack("!HHHHHH", packet[:12])
    # QR bit == 0 means query
    if (flags & 0x8000) != 0 or qdcount < 1:
        return None

    labels: List[str] = []
    offset = 12
    while offset < len(packet):
        length = packet[offset]
        offset += 1
        if length == 0:
            break
        if (length & 0xC0) != 0 or offset + length > len(packet):
            return None
        try:
            labels.append(packet[offset : offset + length].decode("ascii"))
        except UnicodeDecodeError:
            return None
        offset += length

    if offset + 4 > len(packet) or not labels:
        return None

    qtype, qclass = struct.unpack("!HH", packet[offset : offset + 4])
    domain = sanitize_domain(".".join(labels))
    return DNSQuery(
        tx_id=tx_id,
        domain=domain,
        qtype=qtype,
        qclass=qclass,
        question_end_offset=offset + 4,
    )


def build_dns_query(domain: str, qtype: int = QTYPE_A, tx_id: int = 0x1234) -> bytes:
    """Build a standard recursive DNS query packet (useful for tests & health checks)."""
    header = struct.pack("!HHHHHH", tx_id & 0xFFFF, 0x0100, 1, 0, 0, 0)
    parts = [part.encode("ascii") for part in sanitize_domain(domain).split(".") if part]
    qname = b"".join(struct.pack("!B", len(p)) + p for p in parts) + b"\x00"
    question = qname + struct.pack("!HH", qtype, 1)
    return header + question


def build_blocked_response(
    query_packet: bytes,
    query: DNSQuery,
    *,
    use_nxdomain: bool = False,
) -> bytes:
    """Build a DNS response blocking a domain (0.0.0.0/:: sinkhole or NXDOMAIN)."""
    question_section = query_packet[12 : query.question_end_offset]
    req_flags = struct.unpack("!H", query_packet[2:4])[0]
    rd_bit = req_flags & 0x0100

    if use_nxdomain or query.qtype not in (QTYPE_A, QTYPE_AAAA):
        # QR=1, AA=1, RA=1, RCODE=3 (NXDOMAIN)
        resp_flags = 0x8480 | rd_bit | 0x0003
        header = struct.pack("!HHHHHH", query.tx_id, resp_flags, 1, 0, 0, 0)
        return header + question_section

    resp_flags = 0x8480 | rd_bit
    header = struct.pack("!HHHHHH", query.tx_id, resp_flags, 1, 1, 0, 0)
    # Compression pointer to offset 12 (0xC00C)
    if query.qtype == QTYPE_A:
        rdata = socket.inet_aton("0.0.0.0")
        answer = struct.pack("!HHHLH", 0xC00C, QTYPE_A, 1, 60, len(rdata)) + rdata
    else:
        rdata = socket.inet_pton(socket.AF_INET6, "::")
        answer = struct.pack("!HHHLH", 0xC00C, QTYPE_AAAA, 1, 60, len(rdata)) + rdata
    return header + question_section + answer


def build_a_record_response(query_packet: bytes, query: DNSQuery, ipv4_address: str) -> bytes:
    """Build a DNS A-record response redirecting the queried domain to `ipv4_address`."""
    question_section = query_packet[12 : query.question_end_offset]
    req_flags = struct.unpack("!H", query_packet[2:4])[0]
    rd_bit = req_flags & 0x0100
    resp_flags = 0x8480 | rd_bit
    header = struct.pack("!HHHHHH", query.tx_id, resp_flags, 1, 1, 0, 0)
    rdata = socket.inet_aton(ipv4_address)
    answer = struct.pack("!HHHLH", 0xC00C, QTYPE_A, 1, 300, len(rdata)) + rdata
    return header + question_section + answer


class DNSPolicyFilter:
    """Evaluates DNS queries against NT6 allowlist, blocked categories, custom rules, and SafeSearch."""

    def __init__(
        self,
        *,
        blocked_categories: Iterable[str] = (),
        blocked_domains: Iterable[str] = (),
        allowed_domains: Iterable[str] = (),
        safe_search_enabled: bool = True,
        category_map: Optional[Dict[str, Tuple[str, ...]]] = None,
    ):
        self.blocked_categories: Set[str] = {c.strip().lower() for c in blocked_categories if c}
        self.blocked_domains: Set[str] = {
            sanitize_domain(d) for d in blocked_domains if sanitize_domain(d)
        }
        self.allowed_domains: Set[str] = {
            sanitize_domain(d) for d in allowed_domains if sanitize_domain(d)
        }
        self.safe_search_enabled = bool(safe_search_enabled)
        self.category_map = category_map if category_map is not None else CATEGORY_DOMAINS

    def update_from_policy(
        self,
        *,
        blocked_web_categories: Iterable[str],
        safe_search_enabled: bool,
        blocked_domains: Optional[Iterable[str]] = None,
        allowed_domains: Optional[Iterable[str]] = None,
    ) -> None:
        self.blocked_categories = {c.strip().lower() for c in blocked_web_categories if c}
        self.safe_search_enabled = bool(safe_search_enabled)
        if blocked_domains is not None:
            self.blocked_domains = {
                sanitize_domain(d) for d in blocked_domains if sanitize_domain(d)
            }
        if allowed_domains is not None:
            self.allowed_domains = {
                sanitize_domain(d) for d in allowed_domains if sanitize_domain(d)
            }

    def evaluate(self, raw_domain: str) -> DNSDecision:
        """Decide whether to allow, block, or redirect (SafeSearch) a queried domain."""
        domain = sanitize_domain(raw_domain)
        if not domain:
            return DNSDecision(action="allow", domain="", reason="empty_domain")

        # 1. NT6 mandatory allowlist (education, 111 hotline, SOS) ALWAYS wins.
        for nt6_domain in NT6_MANDATORY_ALLOWLIST:
            if domain_matches(domain, nt6_domain):
                return DNSDecision(action="allow", domain=domain, reason="nt6_allowlist")

        # 2. Parent explicit allowlist
        for allowed in self.allowed_domains:
            if domain_matches(domain, allowed):
                return DNSDecision(action="allow", domain=domain, reason="explicit_allowlist")

        # 3. Parent explicit domain blocklist
        for blocked in self.blocked_domains:
            if domain_matches(domain, blocked):
                return DNSDecision(action="block", domain=domain, reason="blocked_domain_rule")

        # 4. Blocked web categories
        for category in self.blocked_categories:
            for cat_domain in self.category_map.get(category, ()):
                if domain_matches(domain, cat_domain):
                    return DNSDecision(
                        action="block",
                        domain=domain,
                        reason=f"blocked_category:{category}",
                    )

        # 5. SafeSearch enforcement
        if self.safe_search_enabled and domain in SAFESEARCH_A_RECORDS:
            return DNSDecision(
                action="safesearch",
                domain=domain,
                reason="safe_search",
                redirect_ip=SAFESEARCH_A_RECORDS[domain],
            )

        return DNSDecision(action="allow", domain=domain, reason="allowed")


class _DNSUDPProtocol(asyncio.DatagramProtocol):
    def __init__(self, proxy: "LocalDNSProxy"):
        self.proxy = proxy
        self.transport: Optional[asyncio.DatagramTransport] = None

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        self.transport = transport  # type: ignore[assignment]

    def datagram_received(self, data: bytes, addr: Tuple[str, int]) -> None:
        asyncio.create_task(self._handle(data, addr))

    async def _handle(self, data: bytes, addr: Tuple[str, int]) -> None:
        response = await self.proxy.handle_packet(data)
        if response and self.transport:
            self.transport.sendto(response, addr)


class LocalDNSProxy:
    """Async UDP local DNS proxy enforcing DNSPolicyFilter and forwarding allowed queries."""

    def __init__(
        self,
        policy_filter: DNSPolicyFilter,
        *,
        listen_host: str = "127.0.0.1",
        listen_port: int = 53,
        upstream_host: str = "1.1.1.1",
        upstream_port: int = 53,
        upstream_timeout: float = 3.0,
        use_nxdomain: bool = False,
        on_event: Optional[Callable[[str, str, Dict[str, Any]], None]] = None,
        upstream_forwarder: Optional[Callable[[bytes], Any]] = None,
    ):
        self.policy_filter = policy_filter
        self.listen_host = listen_host
        self.listen_port = listen_port
        self.upstream_host = upstream_host
        self.upstream_port = upstream_port
        self.upstream_timeout = upstream_timeout
        self.use_nxdomain = use_nxdomain
        self.on_event = on_event
        self._upstream_forwarder = upstream_forwarder
        self._transport: Optional[asyncio.DatagramTransport] = None
        self.bound_port: Optional[int] = None

    async def start(self) -> int:
        """Start listening for UDP DNS queries. Returns the bound port."""
        loop = asyncio.get_running_loop()
        transport, _protocol = await loop.create_datagram_endpoint(
            lambda: _DNSUDPProtocol(self),
            local_addr=(self.listen_host, self.listen_port),
        )
        self._transport = transport
        sockname = transport.get_extra_info("sockname")
        self.bound_port = int(sockname[1]) if sockname else self.listen_port
        logger.info("Local DNS Proxy listening on %s:%d", self.listen_host, self.bound_port)
        return self.bound_port

    def stop(self) -> None:
        """Stop the UDP DNS proxy cleanly."""
        if self._transport:
            self._transport.close()
            self._transport = None
            logger.info("Local DNS Proxy stopped")

    async def _forward_upstream(self, packet: bytes) -> Optional[bytes]:
        if self._upstream_forwarder is not None:
            result = self._upstream_forwarder(packet)
            if asyncio.iscoroutine(result):
                return await result
            return result

        def _sync_exchange() -> Optional[bytes]:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.settimeout(self.upstream_timeout)
                sock.sendto(packet, (self.upstream_host, self.upstream_port))
                data, _ = sock.recvfrom(4096)
                return data

        try:
            return await asyncio.to_thread(_sync_exchange)
        except OSError as error:
            logger.warning("Upstream DNS query failed: %s", error)
            return None

    async def handle_packet(self, packet: bytes) -> Optional[bytes]:
        """Process a raw DNS query packet and return a DNS response packet."""
        query = parse_dns_query(packet)
        if query is None:
            return None

        decision = self.policy_filter.evaluate(query.domain)
        if decision.action == "block":
            if self.on_event:
                self.on_event("blocked_domain", decision.domain, {"reason": decision.reason})
            return build_blocked_response(packet, query, use_nxdomain=self.use_nxdomain)

        if decision.action == "safesearch" and decision.redirect_ip and query.qtype == QTYPE_A:
            if self.on_event:
                self.on_event(
                    "domain_query",
                    decision.domain,
                    {"reason": "safe_search", "redirect_ip": decision.redirect_ip},
                )
            return build_a_record_response(packet, query, decision.redirect_ip)

        if self.on_event:
            self.on_event("domain_query", decision.domain, {"reason": decision.reason})
        return await self._forward_upstream(packet)


class WindowsDNSConfigurator:
    """Helper to point a Windows network interface to 127.0.0.1 and restore DHCP DNS on exit."""

    def __init__(self, interface_name: str = "Wi-Fi", dry_run: bool = False):
        self.interface_name = interface_name
        self.dry_run = dry_run
        self._applied = False

    def enable_local_dns(self, dns_ip: str = "127.0.0.1") -> bool:
        cmd = [
            "netsh",
            "interface",
            "ip",
            "set",
            "dns",
            f"name={self.interface_name}",
            "static",
            dns_ip,
        ]
        if self.dry_run:
            self._applied = True
            return True
        result = subprocess.run(cmd, capture_output=True, text=True, check=False)
        self._applied = result.returncode == 0
        if not self._applied:
            logger.warning("Failed to set Windows DNS (%s): %s", self.interface_name, result.stderr.strip())
        return self._applied

    def restore_dhcp_dns(self) -> bool:
        cmd = [
            "netsh",
            "interface",
            "ip",
            "set",
            "dns",
            f"name={self.interface_name}",
            "dhcp",
        ]
        if self.dry_run:
            self._applied = False
            return True
        result = subprocess.run(cmd, capture_output=True, text=True, check=False)
        ok = result.returncode == 0
        if ok:
            self._applied = False
        else:
            logger.warning("Failed to restore DHCP DNS (%s): %s", self.interface_name, result.stderr.strip())
        return ok
