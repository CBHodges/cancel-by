"""Static PDF active-content detector: scans names (hex escapes decoded) without executing anything."""

import re
import zlib

ACTIVE_NAMES = frozenset({"JavaScript", "JS", "OpenAction", "AA", "Launch", "EmbeddedFile", "EmbeddedFiles",
                          "RichMedia", "XFA", "SubmitForm", "ImportData"})
_NAME = re.compile(rb"/([^\s/<>\[\]()%{}]+)")
_HEX = re.compile(rb"#([0-9A-Fa-f]{2})")
_STREAM = re.compile(rb"stream\r?\n(.*?)endstream", re.DOTALL)
MAX_INFLATED_BYTES = 20 * 1024 * 1024


def _names(data):
    for match in _NAME.finditer(data):
        raw = _HEX.sub(lambda m: bytes([int(m.group(1), 16)]), match.group(1))
        yield raw.decode("latin-1")


def _inflated_streams(data):
    budget = MAX_INFLATED_BYTES
    for match in _STREAM.finditer(data):
        try:
            inflater = zlib.decompressobj()
            chunk = inflater.decompress(match.group(1), budget)
        except zlib.error:
            continue
        budget -= len(chunk)
        yield chunk
        if budget <= 0:
            return


def active_content_flags(data):
    """Sorted active-content names found in raw bytes or inflated (Flate) streams."""
    data = bytes(data)
    found = {name for name in _names(data) if name in ACTIVE_NAMES}
    for chunk in _inflated_streams(data):
        found |= {name for name in _names(chunk) if name in ACTIVE_NAMES}
    return sorted(found)
