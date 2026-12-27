"""Client IP resolution honoring trusted proxies only."""

import ipaddress


def resolve_client_ip(request, trusted_proxy_cidrs=None, trusted_proxy_count=0):
    peer = request.client.host if request.client else None
    if not peer:
        return "0.0.0.0"
    try:
        peer_ip = ipaddress.ip_address(peer)
    except ValueError:
        return "0.0.0.0"

    trusted = False
    networks = []
    if trusted_proxy_cidrs:
        for cidr in trusted_proxy_cidrs:
            try:
                networks.append(ipaddress.ip_network(cidr, strict=False))
            except ValueError:
                continue
    if networks:
        trusted = any(peer_ip in net for net in networks)
    elif trusted_proxy_count and trusted_proxy_count > 0:
        trusted = True

    if not trusted:
        return str(peer_ip)

    xff = request.headers.get("x-forwarded-for")
    if not xff:
        return str(peer_ip)
    parts = [p.strip() for p in xff.split(",") if p.strip()]
    try:
        ips = [ipaddress.ip_address(p) for p in parts]
    except ValueError:
        return str(peer_ip)
    if trusted_proxy_count and trusted_proxy_count > 0 and len(ips) >= trusted_proxy_count:
        idx = len(ips) - trusted_proxy_count
        if idx < 0:
            idx = 0
        return str(ips[idx])
    if networks:
        return str(ips[0]) if ips else str(peer_ip)
    return str(peer_ip)