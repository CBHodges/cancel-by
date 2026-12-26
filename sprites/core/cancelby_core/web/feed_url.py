"""Absolute calendar subscription URL for the owner dashboard (public base URL setting, else the request host)."""

LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1", "testserver")


def base_url(request, configured=None):
    """Public origin: CANCELBY_PUBLIC_URL when set; otherwise the request host, forced to https off-localhost
    (Google Calendar only subscribes to https URLs and the Sprite sits behind an https proxy)."""
    if configured:
        return configured.rstrip("/")
    url = request.base_url
    scheme = "http" if (url.hostname or "") in LOCAL_HOSTS else "https"
    return str(url.replace(scheme=scheme)).rstrip("/")


def feed_url(request, token, configured=None):
    """https://<host>/calendar/<token>.ics"""
    return f"{base_url(request, configured)}/calendar/{token}.ics"
