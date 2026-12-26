"""Composition root: build the agent with local (simulated) or live adapters from settings."""

import os
from pathlib import Path

from .clock import Clock
from .connectors import gateway
from .connectors.agentmail_client import AgentMailClient
from .connectors.box import LocalBoxFolder, SpritesBoxConnector
from .connectors.reader_client import LocalQuarantineReader, SpriteReader
from .extraction.gemini import GeminiExtractor, SpritesGeminiTransport
from .extraction.offline import OfflineExtractor
from .pipeline.agent import Agent
from .storage.db import Database


def default_box(settings):
    """Live Sprites Box connector, or the local demo folder (simulated) in local mode."""
    if settings.mode == "live":
        return SpritesBoxConnector()
    inbox = settings.box_inbox or Path(settings.data_dir) / "box-inbox"
    Path(inbox).mkdir(parents=True, exist_ok=True)
    return LocalBoxFolder(inbox, Path(settings.data_dir) / "box-outbox")


def default_reader(settings):
    """Reader Sprite in live mode; a local quarantine subprocess otherwise."""
    if settings.mode == "live":
        return SpriteReader()
    return LocalQuarantineReader(Path(settings.data_dir) / "quarantine")


def default_extractor(settings):
    """Gemini via the Sprites connector in live mode; the deterministic offline extractor otherwise."""
    if settings.mode == "live":
        return GeminiExtractor(SpritesGeminiTransport())
    return OfflineExtractor()


def default_inbox(settings):
    """AgentMail via connector discovery in live mode; locally only an explicit gateway override connects it."""
    if settings.mode == "live":
        return AgentMailClient()
    overrides = (os.environ.get(name, "").strip() for name in gateway.OVERRIDES["agentmail"])
    return AgentMailClient(base_url=next((url for url in overrides if url), ""))


def build_agent(settings, db=None, clock=None, reader=None, extractor=None, box=None):
    """Wire one Agent; any adapter may be injected (tests, judge demo)."""
    db = db or Database(settings.db_path)
    clock = clock or Clock(as_of=settings.as_of)
    return Agent(db, clock, settings, reader or default_reader(settings),
                 extractor or default_extractor(settings), box or default_box(settings))
