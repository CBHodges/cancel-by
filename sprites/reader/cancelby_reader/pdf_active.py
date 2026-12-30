"""Static PDF active-content detector: scans names (hex escapes decoded) without executing anything."""

import re
import zlib

from .errors import ReaderFailure

ACTIVE_NAMES = frozenset({"JavaScript", "JS", "OpenAction", "AA", "Launch", "EmbeddedFile", "EmbeddedFiles",
                          "RichMedia", "XFA", "SubmitForm", "ImportData"})
_NAME = re.compile(rb"/([^\s/<>\[\]()%{}]+)")
_HEX = re.compile(rb"#([0-9A-Fa-f]{2})")
MAX_INFLATED_BYTES = 20 * 1024 * 1024


def _names(data):
    for match in _NAME.finditer(data):
        raw = _HEX.sub(lambda m: bytes([int(m.group(1), 16)]), match.group(1))
        yield raw.decode("latin-1")


def _streams(data):
    """Yield PDF stream bodies using a linear scan."""
    pos = 0
    while True:
        start = data.find(b"stream", pos)
        if start < 0:
            return
        body = start + len(b"stream")
        if data.startswith(b"\r\n", body):
            body += 2
        elif data.startswith(b"\n", body):
            body += 1
        else:
            pos = start + 1
            continue
        end = data.find(b"endstream", body)
        if end < 0:
            return
        yield data[body:end]
        pos = end + len(b"endstream")


def _inflated_streams(data):
    """Inflate Flate streams; an unscanned remainder past the budget fails closed, never passes."""
    budget = MAX_INFLATED_BYTES
    for stream in _streams(data):
        if budget <= 0:
            raise ReaderFailure("resource_limit", "PDF streams exceed the active-content scan budget")
        try:
            inflater = zlib.decompressobj()
            chunk = inflater.decompress(stream, budget)
        except zlib.error:
            continue
        # A full budget before end-of-stream may hide pending output even when all input was consumed.
        if inflater.unconsumed_tail or (len(chunk) >= budget and not inflater.eof):
            raise ReaderFailure("resource_limit", "PDF streams exceed the active-content scan budget")
        budget -= len(chunk)
        yield chunk


def active_content_flags(data):
    """Sorted active-content names found in raw bytes or inflated (Flate) streams."""
    data = bytes(data)
    found = {name for name in _names(data) if name in ACTIVE_NAMES}
    for chunk in _inflated_streams(data):
        found |= {name for name in _names(chunk) if name in ACTIVE_NAMES}
    return sorted(found)
