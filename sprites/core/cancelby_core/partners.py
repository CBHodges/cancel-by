"""Composition of the optional partner connectors (Pinecone search, Deepgram voice) from settings.

Live mode discovers the Sprites gateways at runtime; local mode only connects through an explicit
gateway override or connection id, so tests and the judge demo never reach an external service.
"""

import json
import os

from .connectors import gateway
from .connectors.deepgram_connector import DeepgramConnector
from .connectors.pinecone_connector import PineconeConnector
from .web import workos_auth


def local_base(provider, env=None):
    """Explicit override URL or connection-id gateway URL for local mode ('' when neither is set)."""
    env = os.environ if env is None else env
    for name in gateway.OVERRIDES[provider]:
        value = (env.get(name) or "").strip()
        if value:
            return value.rstrip("/")
    return gateway.from_connection_id(provider, env) or ""


def _matching_connection(provider, conn_id):
    """Discovered internal URL for the exact provider and connection id."""
    text = gateway._run_list(None)
    try:
        data = json.loads(text) if text else {}
    except (TypeError, ValueError):
        return None
    connections = data.get("connections") if isinstance(data, dict) else None
    if not isinstance(connections, list):
        return None
    for entry in connections:
        if not isinstance(entry, dict):
            continue
        if entry.get("provider") == provider and entry.get("id") == conn_id:
            url = entry.get("gateway_base_url")
            if isinstance(url, str) and url.startswith(("http://", "https://")):
                return url.rstrip("/")
    return None


def live_base(provider, env=None):
    """Use the gateway URL discovered inside the Sprite for a configured connection id."""
    env = os.environ if env is None else env
    for name in gateway.OVERRIDES[provider]:
        value = (env.get(name) or "").strip()
        if value:
            return value.rstrip("/")
    conn_id = (env.get(gateway.CONNECTION_IDS[provider]) or "").strip()
    if not conn_id:
        return None
    if (env.get("SPRITES_GATEWAY_URL") or "").strip():
        return gateway.from_connection_id(provider, env)
    discovery = (env.get("CANCELBY_GATEWAY_DISCOVERY") or "on").strip().lower()
    if discovery in ("0", "off", "false", "no"):
        return None
    return _matching_connection(provider, conn_id)


def default_pinecone(settings, env=None):
    """Pinecone records client (discovery in live mode; overrides only in local mode)."""
    base = live_base("pinecone", env) if settings.mode == "live" else local_base("pinecone", env)
    return PineconeConnector(base, index=settings.pinecone_index, namespace=settings.pinecone_namespace)


def default_deepgram(settings, env=None):
    """Deepgram voice client (discovery in live mode; overrides only in local mode)."""
    base = live_base("deepgram", env) if settings.mode == "live" else local_base("deepgram", env)
    return DeepgramConnector(base, tts_model=settings.deepgram_tts_model)


def status(app_state):
    """Template view of partner features: enabled flags and live/fallback modes (never any credential)."""
    settings = app_state.settings
    return {"pinecone_enabled": bool(settings.feature_pinecone), "pinecone_mode": app_state.pinecone.mode,
            "pinecone_demo_live": bool(getattr(app_state.pinecone, "documents_api", False)),
            "deepgram_enabled": bool(settings.feature_deepgram), "deepgram_mode": app_state.deepgram.mode,
            "workos_enabled": bool(workos_auth.is_configured(settings))}
