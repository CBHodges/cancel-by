"""Deterministic offline extractor (test/demo stand-in for Gemini): sentence-level candidate proposals.

It proposes candidates only; every candidate still passes the exact-quote and semantic gates. Lines
inside hostile regions are never proposed, so injected instructions cannot become candidates.
"""

from ..evidence.injection import hostile_regions, in_hostile_region
from ..evidence.semantics import FIELDS, parse_field

NAME = "offline-deterministic-extractor 1.0"
MODE = "simulated"


class OfflineExtractor:
    """Proposes {field, value, quote} candidates for each recognised sentence of the artifact text."""

    name = NAME
    mode = MODE

    def __init__(self):
        self.calls = 0

    def extract(self, text):
        """Return candidate dicts for the text (never raises on ordinary text)."""
        self.calls += 1
        regions = hostile_regions(text)
        candidates, offset = [], 0
        for raw_line in text.splitlines(keepends=True):
            line = raw_line.rstrip("\r\n")
            if line.strip() and not in_hostile_region(regions, offset, offset + len(line)):
                candidates += self._line_candidates(line)
            offset += len(raw_line)
        return candidates

    @staticmethod
    def _line_candidates(line):
        found = []
        for name in FIELDS:
            try:
                value = parse_field(name, line)
            except ValueError:
                continue
            if value is not None:
                found.append({"field": name, "value": value, "quote": line})
        return found
