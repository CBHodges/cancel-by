"""Composition of the optional partner connectors (Pinecone search, Deepgram voice) from settings.

Live mode discovers the Sprites gateways at runtime; local mode only connects through an explicit
gateway override or connection id, so tests and the judge demo never reach an external service.
"""

import os

from .connectors import gateway
from .connectors.deepgram_connector import DeepgramConnector
from .connectors.pinecone_connector import PineconeConnector


def local_base(provider, env=None):
    """Explicit override URL or connection-id gateway URL for local mode ('' when neither is set)."""
    env = os.environ if env is None else env
    for name in gateway.OVERRIDES[provider]:
        value = (env.get(name) or "").strip()
        if value:
            return value.rstrip("/")
    return gateway.from_connection_id(provider, env) or ""


def default_pinecone(settings, env=None):
    """Pinecone records client (discovery in live mode; overrides only in local mode)."""
    base = None if settings.mode == "live" else local_base("pinecone", env)
    return PineconeConnector(base, index=settings.pinecone_index, namespace=settings.pinecone_namespace)


def default_deepgram(settings, env=None):
    """Deepgram voice client (discovery in live mode; overrides only in local mode)."""
    base = None if settings.mode == "live" else local_base("deepgram", env)
    return DeepgramConnector(base, tts_model=settings.deepgram_tts_model)


def status(app_state):
    """Template view of partner features: enabled flags and live/fallback modes (never any credential)."""
    settings = app_state.settings
    return {"pinecone_enabled": bool(settings.feature_pinecone), "pinecone_mode": app_state.pinecone.mode,
            "deepgram_enabled": bool(settings.feature_deepgram), "deepgram_mode": app_state.deepgram.mode}
