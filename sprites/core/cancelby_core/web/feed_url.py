"""Absolute calendar subscription URL for the owner dashboard (public base URL setting, else a checked request host)."""

import re

from fastapi import HTTPException

LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1", "testserver")
_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
HOST_RE = re.compile(rf"(?:{_LABEL}(?:\.{_LABEL})*\.?|\[[0-9A-Fa-f:.]{{2,45}}\])(?::[0-9]{{1,5}})?")


def checked_host(request):
    """The raw Host header if it is a plain hostname/IPv4/[IPv6] with an optional port, else HTTP 400.

    Rejects CR/LF, userinfo (@), paths, schemes, spaces and anything else that could smuggle a foreign origin."""
    host = request.headers.get("host") or ""
    if len(host) > 260 or not HOST_RE.fullmatch(host):
        raise HTTPException(status_code=400, detail="invalid Host header")
    return host


def base_url(request, configured=None):
    """Public origin: CANCELBY_PUBLIC_URL when set; otherwise the validated request host, forced to https
    off-localhost (Google Calendar only subscribes to https URLs and the Sprite sits behind an https proxy)."""
    if configured:
        return configured.rstrip("/")
    checked_host(request)
    url = request.base_url
    scheme = "http" if (url.hostname or "") in LOCAL_HOSTS else "https"
    return str(url.replace(scheme=scheme)).rstrip("/")


def feed_url(request, token, configured=None):
    """https://<host>/calendar/<token>.ics"""
    return f"{base_url(request, configured)}/calendar/{token}.ics"
