"""Judge-demo reader pin: core's local quarantine may only parse the fixed, manifest-listed demo fixtures.

The public demo never touches owner or Box data. As defense in depth (spec: core never opens untrusted raw
files), every document is checked against fixtures/manifest.sha256.json before the local reader sees it;
any other bytes are refused without parsing.
"""

import hashlib
import json
from pathlib import Path


class UnpinnedDocument(ValueError):
    """Bytes that are not a known demo fixture were offered to the demo reader."""


def pinned_hashes(fixtures_dir):
    """SHA-256 values of every fixture listed in the frozen manifest."""
    manifest = json.loads((Path(fixtures_dir) / "manifest.sha256.json").read_text(encoding="utf-8"))
    return frozenset(entry["sha256"] for entry in manifest.get("files", []))


class ManifestPinnedReader:
    """Wraps the local quarantine reader; refuses anything whose hash is not in the fixture manifest."""

    def __init__(self, inner, allowed):
        self.inner = inner
        self.allowed = frozenset(allowed)
        self.mode = getattr(inner, "mode", "local")

    def read(self, request, content, ocr_enabled):
        """Delegate only for manifest-pinned bytes (hash recomputed here, not trusted from the request)."""
        if hashlib.sha256(bytes(content)).hexdigest() not in self.allowed:
            raise UnpinnedDocument("demo reader only parses manifest-pinned fixtures")
        return self.inner.read(request, content, ocr_enabled)

    def __getattr__(self, name):
        return getattr(self.inner, name)
