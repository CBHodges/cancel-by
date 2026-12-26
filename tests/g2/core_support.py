"""Helpers for core tests: agent factories, in-process reader, scripted extractors and term builders."""

import json
import tempfile
from pathlib import Path

from cancelby_core.clock import Clock
from cancelby_core.connectors.box import LocalBoxFolder
from cancelby_core.connectors.reader_client import LocalQuarantineReader, check_reply
from cancelby_core.engine.terms import Terms
from cancelby_core.extraction.offline import OfflineExtractor
from cancelby_core.pipeline.agent import Agent
from cancelby_core.settings import CoreSettings
from cancelby_core.storage.db import Database
from cancelby_reader.service import read_document

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "fixtures"
ORIGINAL_FILES = {p.name[:3]: f"originals/{p.name}" for p in (FIXTURES / "originals").iterdir()}
FILES = {**ORIGINAL_FILES, "WS01": "outside_kg/WS01_walking_skeleton.txt",
         "F14B": "outside_kg/F14_blank_variant.pdf"}


class InProcessReader:
    """Calls the reader library directly (fast) but keeps the controller-side contract checks."""

    mode = "local"

    def __init__(self, workdir=None):
        self.workdir = Path(workdir or tempfile.mkdtemp(prefix="cb-reader-"))
        self.resets = 0
        self.calls = 0

    def read(self, request, content, ocr_enabled):
        """Return (checked envelope, reset_ok)."""
        self.calls += 1
        envelope = read_document(request, content, ocr_enabled=ocr_enabled, workdir=self.workdir)
        self.resets += 1
        return check_reply(request, json.loads(json.dumps(envelope))), True


class ScriptedExtractor:
    """Fake Gemini returning fixed (possibly hostile) candidates for every document."""

    name = "scripted-fake-gemini"
    mode = "simulated"

    def __init__(self, candidates):
        self.candidates = candidates
        self.calls = 0

    def extract(self, text):
        """Return the scripted candidates (callable form receives the text)."""
        self.calls += 1
        return self.candidates(text) if callable(self.candidates) else list(self.candidates)


def make_agent(tmp, ids=(), as_of="2027-01-01", ocr=False, opt_in=True, reader=None, extractor=None,
               db=None):
    """Agent over a simulated Box folder holding the given fixture IDs."""
    tmp = Path(tmp)
    settings = CoreSettings(data_dir=tmp, feature_ocr=ocr, opt_in_fallbacks=opt_in, as_of=as_of,
                            secure_cookies=False)
    box = LocalBoxFolder(FIXTURES, tmp / "box-outbox", names=[FILES[i] for i in ids] or ["__none__"])
    return Agent(db or Database(":memory:"), Clock(as_of=as_of), settings,
                 reader or InProcessReader(tmp / "q"), extractor or OfflineExtractor(), box)


def subprocess_reader(tmp):
    """The real quarantine-process reader used in production local mode."""
    return LocalQuarantineReader(Path(tmp) / "quarantine")


def terms(**fields):
    """Engine Terms from keyword lists/values: terms(renewal_date=["2027-02-01"], notice=[{...}])."""
    built = Terms()
    for name, values in fields.items():
        for index, value in enumerate(values if isinstance(values, list) else [values]):
            built.add(name, value, f"T#{name}{index}")
    return built


def by_source(agent, prefix):
    """Item row whose source file name starts with prefix (e.g. 'F05')."""
    return next(i for i in agent.items.items() if i["result"]["fields"]["source_name"].startswith(prefix))
