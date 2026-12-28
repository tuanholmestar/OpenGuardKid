"""Capture real UDP DNS packets exchanged with OpenGuard Kids LocalDNSProxy.

Runs LocalDNSProxy safely on an ephemeral loopback port (127.0.0.1:<port>)
without requiring Administrator privileges or modifying host DNS settings.
Records the ACTUAL raw DNS query and response bytes into:
1. docs/evidence/m1_dns_proxy_real_capture.pcap (standard libpcap IPv4/UDP format,
   directly openable in Wireshark with `dns` display filter).
2. docs/evidence/m1_dns_packet_trace.txt (human-readable RFC 1035 packet trace).
"""

from __future__ import annotations

import asyncio
import socket
import struct
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Tuple

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from agent.core.dns_proxy import (
    DNSPolicyFilter,
    LocalDNSProxy,
    build_dns_query,
    parse_dns_query,
)


def _ip_checksum(data: bytes) -> int:
    if len(data) % 2:
        data += b"\x00"
    total = 0
    for i in range(0, len(data), 2):
        total += (data[i] << 8) + data[i + 1]
    while total >> 16:
        total = (total & 0xFFFF) + (total >> 16)
    return (~total) & 0xFFFF


def build_eth_ipv4_udp_frame(
    src_ip: str,
    src_port: int,
    dst_ip: str,
    dst_port: int,
    payload: bytes,
) -> bytes:
    """Wrap real DNS UDP payload in an Ethernet + IPv4 + UDP frame for standard PCAP."""
    eth = b"\x00\x00\x00\x00\x00\x00" + b"\x00\x00\x00\x00\x00\x00" + struct.pack("!H", 0x0800)
    udp_len = 8 + len(payload)
    udp_hdr = struct.pack("!HHHH", src_port, dst_port, udp_len, 0)

    total_len = 20 + udp_len
    ip_hdr_no_csum = struct.pack(
        "!BBHHHBBH4s4s",
        0x45,
        0,
        total_len,
        0,
        0x4000,
        64,
        17,  # UDP
        0,
        socket.inet_aton(src_ip),
        socket.inet_aton(dst_ip),
    )
    csum = _ip_checksum(ip_hdr_no_csum)
    ip_hdr = ip_hdr_no_csum[:10] + struct.pack("!H", csum) + ip_hdr_no_csum[12:]
    return eth + ip_hdr + udp_hdr + payload


def write_pcap(path: Path, frames: List[Tuple[float, bytes]]) -> None:
    """Write standard libpcap (magic 0xa1b2c3d4, LINKTYPE_ETHERNET=1)."""
    with path.open("wb") as f:
        f.write(struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1))
        for ts, frame in frames:
            sec = int(ts)
            usec = int((ts - sec) * 1_000_000)
            f.write(struct.pack("<IIII", sec, usec, len(frame), len(frame)))
            f.write(frame)


def decode_a_records(resp: bytes) -> List[str]:
    """Extract IPv4 A-record addresses from a DNS response packet."""
    if len(resp) < 12:
        return []
    qdcount, ancount = struct.unpack("!HH", resp[4:8])
    if ancount == 0:
        return []
    offset = 12
    # Skip questions
    for _ in range(qdcount):
        while offset < len(resp):
            ln = resp[offset]
            if ln == 0:
                offset += 1
                break
            if (ln & 0xC0) == 0xC0:
                offset += 2
                break
            offset += 1 + ln
        offset += 4  # QTYPE + QCLASS

    ips: List[str] = []
    for _ in range(ancount):
        if offset >= len(resp):
            break
        # Skip NAME
        while offset < len(resp):
            ln = resp[offset]
            if ln == 0:
                offset += 1
                break
            if (ln & 0xC0) == 0xC0:
                offset += 2
                break
            offset += 1 + ln
        if offset + 10 > len(resp):
            break
        rtype, _rclass, _ttl, rdlength = struct.unpack("!HHIH", resp[offset : offset + 10])
        offset += 10
        rdata = resp[offset : offset + rdlength]
        offset += rdlength
        if rtype == 1 and len(rdata) == 4:
            ips.append(socket.inet_ntoa(rdata))
    return ips


RCODE_NAMES = {0: "NOERROR", 1: "FORMERR", 2: "SERVFAIL", 3: "NXDOMAIN", 5: "REFUSED"}


async def main() -> int:
    out_dir = REPO_ROOT / "docs" / "evidence"
    out_dir.mkdir(parents=True, exist_ok=True)

    events: List[Tuple[str, str, dict]] = []
    dns_filter = DNSPolicyFilter(
        blocked_domains=["example.com"],
        safe_search_enabled=True,
    )
    proxy = LocalDNSProxy(
        dns_filter,
        listen_host="127.0.0.1",
        listen_port=0,
        upstream_host="1.1.1.1",
        upstream_port=53,
        use_nxdomain=True,
        on_event=lambda etype, dom, details: events.append((etype, dom, details)),
    )
    bound_port = await proxy.start()

    probes = [
        ("Allowed (NT6 Education)", "vio.edu.vn", 0x1001),
        ("Blocked (Custom Domain)", "example.com", 0x1002),
        ("Blocked (Subdomain)", "sub.example.com", 0x1003),
        ("Blocked (Firefox DoH Canary)", "use-application-dns.net", 0x1004),
    ]

    frames: List[Tuple[float, bytes]] = []
    trace_lines = [
        "=== OpenGuard Kids M1 Real LocalDNSProxy Packet Capture ===",
        f"Timestamp (UTC): {datetime.now(timezone.utc).isoformat()}",
        f"Proxy Listener:  127.0.0.1:{bound_port} (ephemeral loopback; host DNS untouched)",
        "Upstream DNS:    1.1.1.1:53",
        "Note:            PCAP UDP destination port recorded as 53 for standard Wireshark DNS dissector compatibility.",
        "",
    ]

    try:
        def _exchange(pkt: bytes) -> Tuple[int, bytes, float]:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.settimeout(4.0)
                sock.bind(("127.0.0.1", 0))
                cport = sock.getsockname()[1]
                t0 = time.perf_counter()
                sock.sendto(pkt, ("127.0.0.1", bound_port))
                resp, _ = sock.recvfrom(4096)
                return cport, resp, (time.perf_counter() - t0) * 1000.0

        for label, domain, tx_id in probes:
            query_pkt = build_dns_query(domain, tx_id=tx_id)
            ts_req = time.time()
            client_port, resp_pkt, rtt_ms = await asyncio.to_thread(_exchange, query_pkt)
            ts_resp = time.time()

            # Record real DNS bytes into standard PCAP (port 53 so Wireshark auto-dissects DNS)
            frames.append((ts_req, build_eth_ipv4_udp_frame("127.0.0.1", client_port, "127.0.0.1", 53, query_pkt)))
            frames.append((ts_resp, build_eth_ipv4_udp_frame("127.0.0.1", 53, "127.0.0.1", client_port, resp_pkt)))

            flags = struct.unpack("!H", resp_pkt[2:4])[0]
            rcode = flags & 0x0F
            rcode_name = RCODE_NAMES.get(rcode, str(rcode))
            ips = decode_a_records(resp_pkt)
            parsed = parse_dns_query(query_pkt)
            last_ev = events[-1] if events else ("none", "", {})

            trace_lines.append(f"[{label}] QNAME={parsed.domain if parsed else domain} TXID=0x{tx_id:04x}")
            trace_lines.append(f"  -> Query:    {len(query_pkt)} bytes | Hex: {query_pkt.hex()}")
            trace_lines.append(f"  <- Response: {len(resp_pkt)} bytes | RCODE={rcode} ({rcode_name}) | A={ips or '[]'} | RTT={rtt_ms:.3f} ms")
            trace_lines.append(f"  *  Event:    type={last_ev[0]} subject={last_ev[1]} details={last_ev[2]}")
            trace_lines.append("")
    finally:
        proxy.stop()

    pcap_path = out_dir / "m1_dns_proxy_real_capture.pcap"
    trace_path = out_dir / "m1_dns_packet_trace.txt"
    write_pcap(pcap_path, frames)
    trace_path.write_text("\n".join(trace_lines), encoding="utf-8")

    print("\n".join(trace_lines))
    print(f"Saved real PCAP ({pcap_path.stat().st_size} bytes): {pcap_path}")
    print(f"Saved packet trace: {trace_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
