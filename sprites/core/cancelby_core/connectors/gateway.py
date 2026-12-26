"""Sprites connector-gateway discovery: env override first, else `sprite-env connectors list` (JSON).

No gateway URL, connection id or key is ever hardcoded. The gateway holds the provider credentials, so
callers only need the discovered `gateway_base_url` (e.g. http://sprite.internal/v1/gateway/box/<id>).
Shared by cancelby-core (Box, Gemini, AgentMail) and cancelby-notifier (Box reminder log).
"""

import json
import os
import shutil
import subprocess

OVERRIDES = {
    "box": ("CANCELBY_BOX_GATEWAY_URL", "CANCELBY_BOX_CONNECTOR_URL"),
    "gemini": ("CANCELBY_GEMINI_GATEWAY_URL", "CANCELBY_GEMINI_CONNECTOR_URL"),
    "agentmail": ("CANCELBY_AGENTMAIL_GATEWAY_URL", "CANCELBY_AGENTMAIL_CONNECTOR_URL"),
}
LIST_COMMAND = ("sprite-env", "connectors", "list")  # already prints JSON; `--json` is rejected
LIST_TIMEOUT = 15


def parse_connections(text, provider):
    """gateway_base_url of the first connection for `provider` in `sprite-env connectors list` output."""
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return None
    connections = data.get("connections") if isinstance(data, dict) else None
    for entry in connections if isinstance(connections, list) else []:
        if isinstance(entry, dict) and entry.get("provider") == provider:
            url = entry.get("gateway_base_url")
            if isinstance(url, str) and url.startswith(("http://", "https://")):
                return url.rstrip("/")
    return None


def _run_list(runner):
    if runner is None:
        if shutil.which(LIST_COMMAND[0]) is None:
            return None
        runner = subprocess.run
    try:
        proc = runner(list(LIST_COMMAND), capture_output=True, timeout=LIST_TIMEOUT, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    out = proc.stdout
    return out.decode("utf-8", "replace") if isinstance(out, bytes) else out


def discover(provider, env=None, runner=None):
    """Base URL for a provider gateway, or None when not attached (caller reports 'not connected')."""
    env = os.environ if env is None else env
    for name in OVERRIDES.get(provider, ()):
        value = (env.get(name) or "").strip()
        if value:
            return value.rstrip("/")
    if (env.get("CANCELBY_GATEWAY_DISCOVERY") or "on").strip().lower() in ("0", "off", "false", "no"):
        return None
    text = _run_list(runner)
    return parse_connections(text, provider) if text else None


def resolve(explicit, provider):
    """Explicit argument wins ('' disables the connector); None means discover at runtime."""
    if explicit is not None:
        return explicit.rstrip("/")
    return discover(provider) or ""
