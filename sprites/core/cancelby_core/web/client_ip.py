"""Client IP for throttling: the socket peer, or Fly-Client-IP / X-Forwarded-For only from a trusted proxy peer."""

import ipaddress


def _parse(value):
    try:
        return ipaddress.ip_address(value.strip())
    except ValueError:
        return None


def parse_trusted(text):
    """Trusted proxy networks from a comma-separated list of IPs/CIDRs (invalid entries are ignored)."""
    nets = []
    for part in (text or "").split(","):
        try:
            nets.append(ipaddress.ip_network(part.strip(), strict=False))
        except ValueError:
            continue
    return tuple(nets)


def _trusted(addr, nets):
    return addr is not None and any(addr in net for net in nets)


def client_ip(request, trusted_nets=()):
    """Fly-Client-IP, else the rightmost untrusted forwarding hop, else the peer; only a trusted peer's headers count."""
    peer = request.client.host if request.client else "unknown"
    if not trusted_nets or not _trusted(_parse(peer), trusted_nets):
        return peer
    fly = _parse(request.headers.get("fly-client-ip") or "")
    if fly is not None:
        return str(fly)
    chain = [h.strip() for h in request.headers.get("x-forwarded-for", "").split(",") if h.strip()]
    for hop in reversed(chain):
        addr = _parse(hop)
        if addr is None:
            return peer
        if not _trusted(addr, trusted_nets):
            return str(addr)
    return peer
