"""Live Windows 11 VM M1/F2 Demo: LocalDNSProxy RFC 1035 real UDP DNS exchange."""
import asyncio
import socket
import struct
import time
from agent.core.dns_proxy import DNSPolicyFilter, LocalDNSProxy, build_dns_query

RCODES = {0: "NOERROR", 1: "FORMERR", 2: "SERVFAIL", 3: "NXDOMAIN", 5: "REFUSED"}


def parse_a_records(resp: bytes) -> list[str]:
    if len(resp) < 12:
        return []
    qd, an = struct.unpack("!HH", resp[4:8])
    off = 12
    for _ in range(qd):
        while off < len(resp):
            ln = resp[off]
            if ln == 0:
                off += 1
                break
            if (ln & 0xC0) == 0xC0:
                off += 2
                break
            off += 1 + ln
        off += 4
    ips = []
    for _ in range(an):
        if off >= len(resp):
            break
        while off < len(resp):
            ln = resp[off]
            if ln == 0:
                off += 1
                break
            if (ln & 0xC0) == 0xC0:
                off += 2
                break
            off += 1 + ln
        if off + 10 > len(resp):
            break
        rtype, _, _, rlen = struct.unpack("!HHIH", resp[off : off + 10])
        off += 10
        rdata = resp[off : off + rlen]
        off += rlen
        if rtype == 1 and len(rdata) == 4:
            ips.append(socket.inet_ntoa(rdata))
    return ips


def udp_query(port: int, domain: str, tx_id: int) -> tuple[int, list[str], float]:
    pkt = build_dns_query(domain, tx_id=tx_id)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(4.0)
        t0 = time.perf_counter()
        s.sendto(pkt, ("127.0.0.1", port))
        resp, _ = s.recvfrom(4096)
        ms = (time.perf_counter() - t0) * 1000.0
    rcode = resp[3] & 0x0F
    return rcode, parse_a_records(resp), ms


async def main() -> None:
    events = []
    dns_filter = DNSPolicyFilter(
        blocked_domains=["example.com"],
        safe_search_enabled=True,
    )
    proxy = LocalDNSProxy(
        dns_filter,
        listen_host="127.0.0.1",
        listen_port=15353,
        upstream_host="1.1.1.1",
        use_nxdomain=True,
        on_event=lambda etype, dom, meta: events.append((etype, dom, meta.get("reason"))),
    )
    await proxy.start()
    print("=== OpenGuard Kids LocalDNSProxy LIVE on Windows 11 VM (127.0.0.1:15353) ===")
    print("Policy: blocked_domains=['example.com'], NT6 Allowlist=ON, SafeSearch=ON, Mode=NXDOMAIN")
    probes = [
        ("ALLOWED (NT6 Edu)", "vio.edu.vn", 0x2001),
        ("BLOCKED (Domain)", "example.com", 0x2002),
        ("BLOCKED (Subdomain)", "sub.example.com", 0x2003),
        ("BLOCKED (DoH Endpoint)", "dns.google", 0x2004),
    ]
    try:
        for label, dom, txid in probes:
            rcode, ips, ms = await asyncio.to_thread(udp_query, 15353, dom, txid)
            ev = events[-1] if events else ("none", dom, "")
            ip_str = ", ".join(ips[:3]) if ips else "(blocked - no IP)"
            print(f"\n[{label}] QNAME={dom} -> RCODE={rcode} ({RCODES.get(rcode)}) | RTT={ms:.2f} ms")
            print(f"  IPv4  : {ip_str}")
            print(f"  Event : type={ev[0]} | subject={ev[1]} | reason={ev[2]}")
    finally:
        proxy.stop()


if __name__ == "__main__":
    asyncio.run(main())
