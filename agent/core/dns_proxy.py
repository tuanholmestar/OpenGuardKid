"""Local DNS Proxy for category/domain filtering, NT6 allowlist protection, and SafeSearch.

Implements RFC 1035 DNS packet parsing & response building using Python stdlib only
(no external dependencies required). Logs domain-only events (privacy-first NT2).
"""

import asyncio
import ipaddress
import json
import os
import socket
import struct
import subprocess
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Set, Tuple
from urllib.parse import urlparse

from agent.config import get_config_path
from agent.core.classification import ClassificationDataset
from agent.core.logging import get_logger

logger = get_logger("dns_proxy")

DEFAULT_UPSTREAM_DNS = "1.1.1.1"
DNS_BACKUP_FILENAME = "dns_backup.json"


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
        "adult-sim-1.example",
        "adult-sim-2.example",
        "adult-sim-3.example",
        "restricted-sim-1.example",
        "restricted-sim-2.example",
        "restricted-sim-3.example",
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

# Browser DoH canary domains (e.g. Firefox disables DoH when receiving NXDOMAIN).
DOH_CANARY_DOMAINS: Tuple[str, ...] = ("use-application-dns.net",)

# Common DNS-over-HTTPS endpoints. Blocking these prevents browsers using
# the default proxy while leaving ordinary education/emergency domains intact.
DOH_ENDPOINT_DOMAINS: Tuple[str, ...] = (
    "cloudflare-dns.com",
    "mozilla.cloudflare-dns.com",
    "dns.google",
    "dns.google.com",
    "dns.quad9.net",
    "doh.opendns.com",
    "dns.adguard-dns.com",
    "family.adguard-dns.com",
    *DOH_CANARY_DOMAINS,
)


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
        classification_dataset: Optional[ClassificationDataset] = None,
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
        self.classification_dataset = classification_dataset

        # Index: category/group id -> set of bare domains.
        # Primary source is the classification dataset (>=200 items, 6 groups)
        # when provided; otherwise falls back to the legacy category_map.
        self._category_domains: Dict[str, Set[str]] = {}
        for category, domains in self.category_map.items():
            self._category_domains.setdefault(category.strip().lower(), set()).update(
                sanitize_domain(d) for d in domains if sanitize_domain(d)
            )
        if classification_dataset is not None:
            for entry in classification_dataset.index.values():
                self._category_domains.setdefault(entry.group, set()).add(entry.domain)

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

        # Browser DoH canary domains must return NXDOMAIN (reason="doh_canary") per F2.
        for canary_domain in DOH_CANARY_DOMAINS:
            if domain_matches(domain, canary_domain):
                return DNSDecision(action="block", domain=domain, reason="doh_canary")

        # Browser DNS-over-HTTPS endpoints must not bypass the local DNS policy.
        for doh_domain in DOH_ENDPOINT_DOMAINS:
            if domain_matches(domain, doh_domain):
                return DNSDecision(action="block", domain=domain, reason="doh_endpoint")

        # 2. Parent explicit allowlist
        for allowed in self.allowed_domains:
            if domain_matches(domain, allowed):
                return DNSDecision(action="allow", domain=domain, reason="explicit_allowlist")

        # 3. Parent explicit domain blocklist
        for blocked in self.blocked_domains:
            if domain_matches(domain, blocked):
                return DNSDecision(action="block", domain=domain, reason="blocked_domain_rule")

        # 4. Blocked web categories (classification dataset >=200 items, 6 groups).
        for category in self.blocked_categories:
            for cat_domain in self._category_domains.get(category, set()):
                if domain_matches(domain, cat_domain):
                    return DNSDecision(
                        action="block",
                        domain=domain,
                        reason=f"blocked_category:{category}",
                    )

        # 5. SafeSearch enforcement
        if self.safe_search_enabled:
            for safe_domain, redirect_ip in SAFESEARCH_A_RECORDS.items():
                if domain_matches(domain, safe_domain):
                    return DNSDecision(
                        action="safesearch",
                        domain=domain,
                        reason="safe_search",
                        redirect_ip=redirect_ip,
                    )

        return DNSDecision(action="allow", domain=domain, reason="allowed")


def _normalize_host(raw_host: Optional[str]) -> str:
    host = (raw_host or "").strip()
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1].strip()
    return host.rstrip(".").lower()


def is_loopback_or_self_upstream(
    host: Optional[str],
    *,
    listen_host: Optional[str] = None,
    listen_port: Optional[int] = None,
    upstream_port: Optional[int] = None,
) -> bool:
    """Return True if `host` points to loopback, unspecified, or the proxy itself."""
    cleaned = _normalize_host(host)
    if not cleaned:
        return True

    if cleaned == "localhost" or cleaned.endswith(".localhost"):
        return True

    # Strip IPv6 zone scope (e.g. ::1%lo0) before IP address parsing.
    ip_candidate = cleaned.split("%", 1)[0]
    try:
        ip_obj = ipaddress.ip_address(ip_candidate)
    except ValueError:
        ip_obj = None

    if ip_obj is not None:
        if ip_obj.is_loopback or ip_obj.is_unspecified:
            return True
        mapped_v4 = getattr(ip_obj, "ipv4_mapped", None)
        if mapped_v4 is not None and (mapped_v4.is_loopback or mapped_v4.is_unspecified):
            return True

    if listen_host:
        normalized_listen = _normalize_host(listen_host)
        if cleaned == normalized_listen:
            if listen_port is None or upstream_port is None or listen_port == upstream_port:
                return True

    return False


def validate_upstream_host(
    upstream_host: str,
    *,
    listen_host: str = "127.0.0.1",
    listen_port: int = 53,
    upstream_port: int = 53,
) -> str:
    """Validate upstream DNS host to prevent recursive forwarding loops."""
    if is_loopback_or_self_upstream(
        upstream_host,
        listen_host=listen_host,
        listen_port=listen_port,
        upstream_port=upstream_port,
    ):
        raise ValueError(
            f"Refusing unsafe loopback/self DNS upstream '{upstream_host}'; "
            f"configure an external resolver such as '{DEFAULT_UPSTREAM_DNS}'."
        )
    return _normalize_host(upstream_host)


def resolve_safe_upstream(
    upstream_host: Optional[str],
    *,
    fallback: str = DEFAULT_UPSTREAM_DNS,
    listen_host: str = "127.0.0.1",
    listen_port: int = 53,
    upstream_port: int = 53,
) -> str:
    """Return a validated upstream DNS host, falling back safely to `fallback`."""
    try:
        return validate_upstream_host(
            upstream_host or "",
            listen_host=listen_host,
            listen_port=listen_port,
            upstream_port=upstream_port,
        )
    except ValueError as error:
        logger.warning("%s Falling back to %s.", error, fallback)
        return fallback


def flush_dns_cache(
    *,
    dry_run: bool = False,
    runner: Optional[Callable[[List[str]], Any]] = None,
    force: bool = False,
) -> bool:
    """Flush the OS DNS resolver cache (Windows `ipconfig /flushdns`; no-op elsewhere/tests)."""
    if dry_run:
        return True
    if runner is None and not force:
        if os.name != "nt" or os.getenv("PYTEST_CURRENT_TEST"):
            return False

    cmd = ["ipconfig", "/flushdns"]
    try:
        if runner is not None:
            result = runner(cmd)
        else:
            result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    except OSError as error:
        logger.warning("Failed to execute ipconfig /flushdns: %s", error)
        return False

    ok = getattr(result, "returncode", 1) == 0
    if not ok:
        stderr = (getattr(result, "stderr", "") or "").strip()
        logger.warning("ipconfig /flushdns returned non-zero status: %s", stderr)
    return ok


def get_dns_backup_path() -> Path:
    """Return default persistent JSON path for Windows DNS adapter backup."""
    return get_config_path() / DNS_BACKUP_FILENAME


def _parse_ip_for_family(token: str, family: int) -> Optional[str]:
    cleaned = token.strip().rstrip(",")
    if not cleaned or cleaned.lower() == "none":
        return None
    ip_text = cleaned.split("%", 1)[0]
    try:
        ip_obj = ipaddress.ip_address(ip_text)
    except ValueError:
        return None
    if family == 4 and ip_obj.version != 4:
        return None
    if family == 6 and ip_obj.version != 6:
        return None
    return cleaned


def _sanitize_dns_server_list(servers: Iterable[str]) -> List[str]:
    """Strip empty and loopback/self addresses so 127.0.0.1/::1 never enter DNS backups."""
    cleaned: List[str] = []
    for raw in servers:
        srv = str(raw or "").strip()
        if srv and not is_loopback_or_self_upstream(srv):
            cleaned.append(srv)
    return cleaned


def _parse_netsh_dns_output_detail(
    output: str,
    *,
    family: int = 4,
) -> Tuple[bool, List[str], bool]:
    """Parse `netsh interface ipv4/ipv6 show dnsservers` into `(is_dhcp, servers, loopback_only)`.

    `loopback_only` is True when the adapter was configured exclusively with loopback
    addresses (e.g. `127.0.0.1` / `::1` left behind by an unrecovered Agent crash).
    """
    is_dhcp: Optional[bool] = None
    servers: List[str] = []
    collecting_servers = False

    for raw_line in (output or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        lower = line.lower()

        if "dhcp" in lower and ("dns" in lower or "configured" in lower or ":" in line):
            is_dhcp = True
            collecting_servers = True
            if ":" in line:
                _, after = line.split(":", 1)
                ip_val = _parse_ip_for_family(after.strip(), family)
                if ip_val:
                    servers.append(ip_val)
            continue

        if ("statically configured" in lower or "static" in lower) and ":" in line:
            is_dhcp = False
            collecting_servers = True
            _, after = line.split(":", 1)
            ip_val = _parse_ip_for_family(after.strip(), family)
            if ip_val:
                servers.append(ip_val)
            continue

        if is_dhcp is None and ":" in line:
            _, after = line.split(":", 1)
            ip_val = _parse_ip_for_family(after.strip(), family)
            if ip_val:
                # Localized non-English Windows static DNS line (no "DHCP" label, valid IP after ':').
                is_dhcp = False
                collecting_servers = True
                servers.append(ip_val)
                continue

        if collecting_servers:
            # Stop collecting when the next key:value header (e.g. "Register with which suffix:") begins.
            if ":" in line and _parse_ip_for_family(line, family) is None:
                collecting_servers = False
                continue
            ip_val = _parse_ip_for_family(line, family)
            if ip_val:
                servers.append(ip_val)

    if is_dhcp is None:
        return True, [], False

    non_loopback = _sanitize_dns_server_list(servers)
    loopback_only = bool(servers and not non_loopback)

    if not is_dhcp:
        if loopback_only:
            # Adapter was already pointed exclusively at loopback (e.g., from an unrecovered crash).
            # Fall back to DHCP unless a verified recovered backup overrides it.
            return True, [], True
        return False, non_loopback, False

    return True, non_loopback, loopback_only


def _parse_netsh_dns_raw_servers(
    output: str,
    *,
    family: int = 4,
) -> Tuple[bool, List[str]]:
    """Parse `netsh interface ipv4/ipv6 show dnsservers` preserving raw servers (including 127.0.0.1)."""
    is_dhcp: Optional[bool] = None
    servers: List[str] = []
    collecting_servers = False

    for raw_line in (output or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        lower = line.lower()

        if "dhcp" in lower and ("dns" in lower or "configured" in lower or ":" in line):
            is_dhcp = True
            collecting_servers = True
            if ":" in line:
                _, after = line.split(":", 1)
                ip_val = _parse_ip_for_family(after.strip(), family)
                if ip_val:
                    servers.append(ip_val)
            continue

        if ("statically configured" in lower or "static" in lower) and ":" in line:
            is_dhcp = False
            collecting_servers = True
            _, after = line.split(":", 1)
            ip_val = _parse_ip_for_family(after.strip(), family)
            if ip_val:
                servers.append(ip_val)
            continue

        if is_dhcp is None and ":" in line:
            _, after = line.split(":", 1)
            ip_val = _parse_ip_for_family(after.strip(), family)
            if ip_val:
                is_dhcp = False
                collecting_servers = True
                servers.append(ip_val)
                continue

        if collecting_servers:
            if ":" in line and _parse_ip_for_family(line, family) is None:
                collecting_servers = False
                continue
            ip_val = _parse_ip_for_family(line, family)
            if ip_val:
                servers.append(ip_val)

    return (True if is_dhcp is None else is_dhcp), servers


def is_process_elevated() -> bool:
    """Return True if the current process runs with Administrator / root privileges."""
    if os.name == "nt":
        try:
            import ctypes

            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            return False
    geteuid = getattr(os, "geteuid", None)
    if callable(geteuid):
        try:
            return int(geteuid()) == 0
        except Exception:
            return False
    return False


def check_adapter_dns_status(
    interface_name: str,
    expected_dns: str = "127.0.0.1",
    *,
    runner: Optional[Callable[[List[str]], Any]] = None,
) -> Dict[str, Any]:
    """Read-only check whether a Windows network adapter still points to `expected_dns`.

    Never mutates adapter settings or disrupts connectivity.
    """
    iface = (interface_name or "").strip()
    expected_norm = _normalize_host(expected_dns) or "127.0.0.1"
    elevated = is_process_elevated()

    if not iface:
        return {
            "interface_name": iface,
            "expected_dns": expected_norm,
            "configured_dns": [],
            "is_dhcp": False,
            "matches_expected": False,
            "tampered": False,
            "check_ok": False,
            "is_elevated": elevated,
            "error": "Missing interface name",
        }

    cmd = ["netsh", "interface", "ipv4", "show", "dnsservers", f"name={iface}"]
    try:
        if runner is not None:
            result = runner(cmd)
        elif os.name == "nt":
            result = subprocess.run(cmd, capture_output=True, text=True, check=False)
        else:
            return {
                "interface_name": iface,
                "expected_dns": expected_norm,
                "configured_dns": [],
                "is_dhcp": False,
                "matches_expected": False,
                "tampered": False,
                "check_ok": False,
                "is_elevated": elevated,
                "error": "Adapter DNS inspection requires Windows netsh",
            }
    except OSError as error:
        logger.warning("Failed to inspect adapter DNS (%s): %s", iface, error)
        return {
            "interface_name": iface,
            "expected_dns": expected_norm,
            "configured_dns": [],
            "is_dhcp": False,
            "matches_expected": False,
            "tampered": False,
            "check_ok": False,
            "is_elevated": elevated,
            "error": str(error),
        }

    if getattr(result, "returncode", 1) != 0:
        stderr = (getattr(result, "stderr", "") or getattr(result, "stdout", "") or "").strip()
        return {
            "interface_name": iface,
            "expected_dns": expected_norm,
            "configured_dns": [],
            "is_dhcp": False,
            "matches_expected": False,
            "tampered": False,
            "check_ok": False,
            "is_elevated": elevated,
            "error": stderr or "netsh returned non-zero status",
        }

    stdout = getattr(result, "stdout", "") or ""
    is_dhcp, raw_servers = _parse_netsh_dns_raw_servers(stdout, family=4)
    normalized_servers = [_normalize_host(s) for s in raw_servers if _normalize_host(s)]
    matches_expected = (
        not is_dhcp
        and bool(normalized_servers)
        and all(server == expected_norm for server in normalized_servers)
    )
    return {
        "interface_name": iface,
        "expected_dns": expected_norm,
        "configured_dns": raw_servers,
        "is_dhcp": is_dhcp,
        "matches_expected": matches_expected,
        "tampered": not matches_expected,
        "check_ok": True,
        "is_elevated": elevated,
        "error": None,
    }


BROWSER_DOH_HARDENING_SCRIPT = "agent/scripts/vm-dns-hardening.ps1"

_BROWSER_DOH_POLICY_SPECS: Dict[str, Dict[str, Any]] = {
    "chrome": {
        "subkey": r"SOFTWARE\Policies\Google\Chrome",
        "registry_path": r"HKLM\SOFTWARE\Policies\Google\Chrome",
        "value_name": "DnsOverHttpsMode",
        "expected_value": "off",
    },
    "edge": {
        "subkey": r"SOFTWARE\Policies\Microsoft\Edge",
        "registry_path": r"HKLM\SOFTWARE\Policies\Microsoft\Edge",
        "value_name": "DnsOverHttpsMode",
        "expected_value": "off",
    },
    "firefox": {
        "subkey": r"SOFTWARE\Policies\Mozilla\Firefox\DNSOverHTTPS",
        "registry_path": r"HKLM\SOFTWARE\Policies\Mozilla\Firefox\DNSOverHTTPS",
        "value_name": "Enabled",
        "expected_value": 0,
    },
}


def _default_hklm_reg_reader(subkey: str, value_name: str) -> Any:
    """Strictly read-only HKLM registry lookup using winreg.KEY_READ."""
    if os.name != "nt":
        return None
    try:
        import winreg  # type: ignore[import-not-found]
    except ImportError:
        return None

    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, subkey, 0, winreg.KEY_READ) as key:
            value, _reg_type = winreg.QueryValueEx(key, value_name)
            return value
    except (FileNotFoundError, OSError):
        return None


def inspect_browser_doh_policies(
    reg_reader: Optional[Callable[[str, str], Any]] = None,
) -> Dict[str, Dict[str, Any]]:
    """Read-only inspection of Chrome, Edge, and Firefox enterprise DoH policies.

    Never writes to the Windows Registry. Returns structured status per browser
    indicating whether DoH is disabled via official HKLM policy keys.
    """
    reader = reg_reader or _default_hklm_reg_reader
    results: Dict[str, Dict[str, Any]] = {}

    for browser, spec in _BROWSER_DOH_POLICY_SPECS.items():
        try:
            raw_value = reader(spec["subkey"], spec["value_name"])
        except (FileNotFoundError, KeyError, OSError):
            raw_value = None

        expected = spec["expected_value"]
        if isinstance(expected, str):
            configured = isinstance(raw_value, str) and raw_value.strip().lower() == expected
        else:
            configured = isinstance(raw_value, int) and raw_value == expected

        results[browser] = {
            "configured": configured,
            "raw_value": raw_value,
            "registry_path": spec["registry_path"],
            "value_name": spec["value_name"],
            "expected_value": expected,
            "recommended_script": BROWSER_DOH_HARDENING_SCRIPT,
            "requires_admin_to_configure": True,
        }

    return results


def parse_netsh_dns_output(output: str, *, family: int = 4) -> Tuple[bool, List[str]]:
    """Parse `netsh interface ipv4/ipv6 show dnsservers` output into `(is_dhcp, servers)`.

    Filters out loopback servers from backups so crash recovery never restores
    a broken 127.0.0.1 / ::1 resolver.
    """
    is_dhcp, servers, _ = _parse_netsh_dns_output_detail(output, family=family)
    return is_dhcp, servers


@dataclass
class AdapterDNSBackup:
    """Original IPv4/IPv6 DNS configuration and DHCP flags for a Windows network adapter."""

    interface_name: str
    ipv4_dhcp: bool = True
    ipv4_servers: List[str] = field(default_factory=list)
    ipv6_dhcp: bool = True
    ipv6_servers: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        clean_v4 = _sanitize_dns_server_list(self.ipv4_servers)
        clean_v6 = _sanitize_dns_server_list(self.ipv6_servers)
        v4_dhcp = bool(self.ipv4_dhcp) or bool(self.ipv4_servers and not clean_v4)
        v6_dhcp = bool(self.ipv6_dhcp) or bool(self.ipv6_servers and not clean_v6)
        return {
            "interface_name": self.interface_name,
            "ipv4_dhcp": v4_dhcp,
            "ipv4_servers": clean_v4,
            "ipv6_dhcp": v6_dhcp,
            "ipv6_servers": clean_v6,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AdapterDNSBackup":
        raw_v4 = [str(s).strip() for s in (data.get("ipv4_servers") or []) if str(s).strip()]
        raw_v6 = [str(s).strip() for s in (data.get("ipv6_servers") or []) if str(s).strip()]
        clean_v4 = _sanitize_dns_server_list(raw_v4)
        clean_v6 = _sanitize_dns_server_list(raw_v6)
        v4_dhcp = bool(data.get("ipv4_dhcp", True)) or bool(raw_v4 and not clean_v4)
        v6_dhcp = bool(data.get("ipv6_dhcp", True)) or bool(raw_v6 and not clean_v6)
        return cls(
            interface_name=str(data.get("interface_name") or "").strip(),
            ipv4_dhcp=v4_dhcp,
            ipv4_servers=clean_v4,
            ipv6_dhcp=v6_dhcp,
            ipv6_servers=clean_v6,
        )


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
        upstream_host: str = DEFAULT_UPSTREAM_DNS,
        upstream_port: int = 53,
        upstream_timeout: float = 3.0,
        use_nxdomain: bool = False,
        on_event: Optional[Callable[[str, str, Dict[str, Any]], None]] = None,
        upstream_forwarder: Optional[Callable[[bytes], Any]] = None,
    ):
        validated_upstream = validate_upstream_host(
            upstream_host,
            listen_host=listen_host,
            listen_port=listen_port,
            upstream_port=upstream_port,
        )
        self.policy_filter = policy_filter
        self.listen_host = listen_host
        self.listen_port = listen_port
        self.upstream_host = validated_upstream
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
            force_nxdomain = self.use_nxdomain or decision.reason == "doh_canary"
            return build_blocked_response(packet, query, use_nxdomain=force_nxdomain)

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
    """Manages Windows adapter DNS backup, switch to 127.0.0.1, crash recovery, and rollback."""

    def __init__(
        self,
        interface_name: str = "Wi-Fi",
        dry_run: bool = False,
        *,
        interfaces: Optional[Iterable[str]] = None,
        backup_path: Optional[Path] = None,
        command_runner: Optional[Callable[[List[str]], Any]] = None,
    ):
        self.interface_name = interface_name
        if interfaces is not None:
            self.interfaces: List[str] = [
                str(name).strip() for name in interfaces if str(name).strip()
            ]
        else:
            self.interfaces = [interface_name.strip()] if interface_name and interface_name.strip() else []
        self.dry_run = dry_run
        self.backup_path: Path = Path(backup_path) if backup_path is not None else get_dns_backup_path()
        self._runner = command_runner or self._default_run
        self._custom_runner = command_runner is not None
        self._applied = False
        self._recovered_adapters: Dict[str, AdapterDNSBackup] = {}

    @staticmethod
    def _default_run(cmd: List[str]) -> subprocess.CompletedProcess:
        return subprocess.run(cmd, capture_output=True, text=True, check=False)

    def _run_cmd(self, cmd: List[str]) -> Any:
        try:
            return self._runner(cmd)
        except OSError as error:
            logger.warning("DNS command %s failed: %s", cmd, error)
            return subprocess.CompletedProcess(cmd, returncode=1, stdout="", stderr=str(error))

    def has_stale_backup(self) -> bool:
        """Return True if a persisted DNS backup file exists on disk."""
        return self.backup_path.exists()

    def load_backup(self) -> Optional[Dict[str, Any]]:
        """Read the persisted DNS backup JSON file, returning None if absent or invalid."""
        if not self.backup_path.exists():
            return None
        try:
            data = json.loads(self.backup_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            logger.warning("Failed to read DNS backup file %s: %s", self.backup_path, error)
            return None
        if not isinstance(data, dict) or not isinstance(data.get("adapters"), list):
            logger.warning("Malformed DNS backup file %s", self.backup_path)
            return None
        return data

    def _write_backup_atomic(self, payload: Dict[str, Any]) -> None:
        self.backup_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.backup_path.with_suffix(self.backup_path.suffix + ".tmp")
        tmp_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp_path, self.backup_path)

    def _save_backup(self, payload: Dict[str, Any], *, overwrite: bool = False) -> bool:
        """Sanitize and persist DNS backup atomically, refusing to overwrite an existing valid backup."""
        if not overwrite and self.load_backup() is not None:
            logger.info("Preserving existing DNS backup at %s (overwrite refused)", self.backup_path)
            return False

        sanitized_adapters = [
            AdapterDNSBackup.from_dict(item).to_dict()
            for item in (payload.get("adapters") or [])
            if isinstance(item, dict) and str(item.get("interface_name") or "").strip()
        ]
        clean_payload = dict(payload)
        clean_payload["adapters"] = sanitized_adapters
        self._write_backup_atomic(clean_payload)
        return True

    def _remove_backup_file(self) -> None:
        try:
            if self.backup_path.exists():
                self.backup_path.unlink()
        except OSError as error:
            logger.warning("Failed to remove DNS backup file %s: %s", self.backup_path, error)

    def capture_adapter_state(self, interface_name: str) -> AdapterDNSBackup:
        """Capture an adapter's current IPv4 and IPv6 DNS servers and DHCP flags.

        If the adapter still reports loopback (`127.0.0.1` / `::1`) after crash recovery,
        preserves the pre-crash recovered adapter settings instead of losing original DNS.
        """
        if self.dry_run and not self._custom_runner:
            return AdapterDNSBackup(interface_name=interface_name)

        recovered = self._recovered_adapters.get(interface_name.strip().lower())

        v4_res = self._run_cmd(
            ["netsh", "interface", "ipv4", "show", "dnsservers", f"name={interface_name}"]
        )
        if getattr(v4_res, "returncode", 1) == 0:
            v4_dhcp, v4_servers, v4_loopback_only = _parse_netsh_dns_output_detail(
                getattr(v4_res, "stdout", ""), family=4
            )
            if v4_loopback_only and recovered is not None:
                v4_dhcp = recovered.ipv4_dhcp
                v4_servers = list(recovered.ipv4_servers)
        elif recovered is not None:
            v4_dhcp, v4_servers = recovered.ipv4_dhcp, list(recovered.ipv4_servers)
        else:
            v4_dhcp, v4_servers = True, []

        v6_res = self._run_cmd(
            ["netsh", "interface", "ipv6", "show", "dnsservers", f"name={interface_name}"]
        )
        if getattr(v6_res, "returncode", 1) == 0:
            v6_dhcp, v6_servers, v6_loopback_only = _parse_netsh_dns_output_detail(
                getattr(v6_res, "stdout", ""), family=6
            )
            if v6_loopback_only and recovered is not None:
                v6_dhcp = recovered.ipv6_dhcp
                v6_servers = list(recovered.ipv6_servers)
        elif recovered is not None:
            v6_dhcp, v6_servers = recovered.ipv6_dhcp, list(recovered.ipv6_servers)
        else:
            v6_dhcp, v6_servers = True, []

        return AdapterDNSBackup(
            interface_name=interface_name,
            ipv4_dhcp=v4_dhcp,
            ipv4_servers=v4_servers,
            ipv6_dhcp=v6_dhcp,
            ipv6_servers=v6_servers,
        )

    def backup_current_dns(self, local_dns: str = "127.0.0.1") -> List[AdapterDNSBackup]:
        """Persist original DNS settings of all target adapters before modification.

        If a backup file already exists (e.g. from an unrecovered crash), preserve the
        original backup instead of overwriting it with 127.0.0.1.
        """
        existing = self.load_backup()
        if existing is not None:
            logger.info("Preserving existing DNS backup at %s", self.backup_path)
            return [
                AdapterDNSBackup.from_dict(item)
                for item in existing["adapters"]
                if isinstance(item, dict) and item.get("interface_name")
            ]

        adapters = [self.capture_adapter_state(iface) for iface in self.interfaces]
        payload = {
            "version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "pid": os.getpid(),
            "local_dns": local_dns,
            "adapters": [adapter.to_dict() for adapter in adapters],
        }
        if self._save_backup(payload, overwrite=False):
            logger.info("Saved DNS backup for %d adapter(s) to %s", len(adapters), self.backup_path)
        return adapters

    def _restore_family_dns(
        self,
        interface_name: str,
        *,
        family: str,
        is_dhcp: bool,
        servers: List[str],
    ) -> bool:
        if is_dhcp:
            res = self._run_cmd(
                ["netsh", "interface", family, "set", "dnsservers", f"name={interface_name}", "source=dhcp"]
            )
            return getattr(res, "returncode", 1) == 0

        if not servers:
            res = self._run_cmd(
                ["netsh", "interface", family, "delete", "dnsservers", f"name={interface_name}", "address=all"]
            )
            return getattr(res, "returncode", 1) == 0

        first_res = self._run_cmd(
            [
                "netsh",
                "interface",
                family,
                "set",
                "dnsservers",
                f"name={interface_name}",
                "source=static",
                f"address={servers[0]}",
                "register=primary",
                "validate=no",
            ]
        )
        if getattr(first_res, "returncode", 1) != 0:
            return False

        for idx, extra_srv in enumerate(servers[1:], start=2):
            add_res = self._run_cmd(
                [
                    "netsh",
                    "interface",
                    family,
                    "add",
                    "dnsservers",
                    f"name={interface_name}",
                    f"address={extra_srv}",
                    f"index={idx}",
                    "validate=no",
                ]
            )
            if getattr(add_res, "returncode", 1) != 0:
                return False
        return True

    def enable_local_dns(
        self,
        dns_ip: str = "127.0.0.1",
        *,
        clear_ipv6_dns: bool = False,
    ) -> bool:
        """Backup original adapter DNS settings to disk, then point adapters to `dns_ip`."""
        if not self.interfaces:
            logger.warning("No network interfaces configured for WindowsDNSConfigurator")
            return False

        had_existing_backup = self.load_backup() is not None
        self.backup_current_dns(local_dns=dns_ip)

        if self.dry_run:
            self._applied = True
            return True

        all_ok = True
        any_changed = False
        for iface in self.interfaces:
            cmd = [
                "netsh",
                "interface",
                "ipv4",
                "set",
                "dnsservers",
                f"name={iface}",
                "source=static",
                f"address={dns_ip}",
                "register=primary",
                "validate=no",
            ]
            result = self._run_cmd(cmd)
            if getattr(result, "returncode", 1) == 0:
                any_changed = True
                if clear_ipv6_dns:
                    self._run_cmd(
                        [
                            "netsh",
                            "interface",
                            "ipv6",
                            "delete",
                            "dnsservers",
                            f"name={iface}",
                            "address=all",
                        ]
                    )
            else:
                all_ok = False
                stderr = (getattr(result, "stderr", "") or "").strip()
                logger.warning("Failed to set Windows DNS (%s): %s", iface, stderr)

        if all_ok:
            self._applied = True
            self.flush_dns_cache()
            return True

        if any_changed:
            # Roll back partial modifications immediately so adapters are never left half-configured.
            logger.warning("Partial DNS switch failure; rolling back from backup")
            self.restore_from_backup()
        else:
            # Nothing was modified; remove the freshly created backup only if we created it now.
            # Never remove a pre-existing stale backup from an unrecovered crash!
            if not self._applied and not had_existing_backup:
                self._remove_backup_file()
        self._applied = False
        return False

    def _restore_from_backup_internal(self, *, clear_recovered_cache: bool) -> bool:
        if not self.backup_path.exists():
            return False

        backup = self.load_backup()
        if backup is None:
            # Corrupted backup file: safest crash recovery is restoring DHCP on known interfaces.
            logger.warning("DNS backup corrupted; falling back to DHCP restore")
            ok = self.restore_dhcp_dns()
            if ok:
                self._remove_backup_file()
                if clear_recovered_cache:
                    self._recovered_adapters.clear()
            return ok

        adapters = [
            AdapterDNSBackup.from_dict(item)
            for item in backup.get("adapters", [])
            if isinstance(item, dict) and item.get("interface_name")
        ]
        if not adapters:
            self._remove_backup_file()
            self._applied = False
            if clear_recovered_cache:
                self._recovered_adapters.clear()
            return True

        if self.dry_run:
            self._remove_backup_file()
            self._applied = False
            if clear_recovered_cache:
                self._recovered_adapters.clear()
            return True

        all_ok = True
        for adapter in adapters:
            v4_ok = self._restore_family_dns(
                adapter.interface_name,
                family="ipv4",
                is_dhcp=adapter.ipv4_dhcp,
                servers=adapter.ipv4_servers,
            )
            v6_ok = self._restore_family_dns(
                adapter.interface_name,
                family="ipv6",
                is_dhcp=adapter.ipv6_dhcp,
                servers=adapter.ipv6_servers,
            )
            if not (v4_ok and v6_ok):
                all_ok = False
                logger.warning("Failed to fully restore DNS for adapter %s", adapter.interface_name)

        self.flush_dns_cache()
        if all_ok:
            self._remove_backup_file()
            self._applied = False
            if clear_recovered_cache:
                self._recovered_adapters.clear()
        return all_ok

    def restore_from_backup(self) -> bool:
        """Restore each adapter's original IPv4/IPv6 DNS and DHCP mode from `dns_backup.json`."""
        return self._restore_from_backup_internal(clear_recovered_cache=True)

    def recover_from_stale_backup(self) -> bool:
        """Startup crash-recovery hook: restore DNS if a stale backup file exists."""
        if not self.has_stale_backup():
            return False
        existing = self.load_backup()
        if existing is not None:
            for item in existing.get("adapters", []):
                if isinstance(item, dict) and str(item.get("interface_name") or "").strip():
                    parsed = AdapterDNSBackup.from_dict(item)
                    self._recovered_adapters[parsed.interface_name.lower()] = parsed
        logger.warning(
            "Detected stale DNS backup at %s from an unclean prior exit; restoring original DNS.",
            self.backup_path,
        )
        return self._restore_from_backup_internal(clear_recovered_cache=False)

    def restore_dhcp_dns(self) -> bool:
        """Emergency fallback to restore IPv4/IPv6 DNS to DHCP on configured interfaces."""
        if self.dry_run:
            self._remove_backup_file()
            self._applied = False
            return True

        all_ok = True
        for iface in self.interfaces:
            v4_ok = self._restore_family_dns(iface, family="ipv4", is_dhcp=True, servers=[])
            v6_ok = self._restore_family_dns(iface, family="ipv6", is_dhcp=True, servers=[])
            if not (v4_ok and v6_ok):
                all_ok = False
                logger.warning("Failed to restore DHCP DNS (%s)", iface)

        self.flush_dns_cache()
        if all_ok:
            self._remove_backup_file()
            self._applied = False
        return all_ok

    def flush_dns_cache(self) -> bool:
        """Flush Windows DNS resolver cache."""
        runner = self._runner if self._custom_runner else None
        return flush_dns_cache(dry_run=self.dry_run, runner=runner)
