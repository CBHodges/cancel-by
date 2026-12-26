"""Deterministic offline glyph OCR: recognizes 5x7 bitmap-font text lines on a 1-bit page render.

The engine infers the stroke scale S, finds text line bands, aligns a 6S-wide character grid and
matches every cell exactly against the glyph table. Any unknown cell fails the whole page
(low_confidence) so no partial or guessed text ever leaves the reader.
"""

import re
import time
from collections import Counter

from .errors import ReaderFailure
from .glyph_font import GLYPH_HEIGHT, GLYPH_WIDTH, glyph_key, glyph_lookup

ENGINE = "cancelby-glyph-ocr 1.0"
_RUN = re.compile(r"1+")
_GLYPHS = glyph_lookup()
_PROBE_CELLS = 12


class _Page:
    """Lazy bit-string view of bitmap rows ("1" = ink) with an optional time budget."""

    def __init__(self, bitmap, deadline):
        self.bitmap = bitmap
        self.deadline = deadline
        self._cache = {}

    def row(self, y):
        if y not in self._cache:
            if y < 0 or y >= self.bitmap.height:
                self._cache[y] = ""
            else:
                raw = self.bitmap.rows[y]
                self._cache[y] = bin(int.from_bytes(raw, "big"))[2:].zfill(len(raw) * 8)[:self.bitmap.width]
        return self._cache[y]

    def ink(self, x, y):
        line = self.row(y)
        return 0 <= x < len(line) and line[x] == "1"

    def tick(self):
        if self.deadline is not None and time.monotonic() > self.deadline:
            raise ReaderFailure("timeout", "OCR time limit exceeded", ocr_invocations=1)


def _scale(page, ink_rows):
    runs = Counter()
    for y in ink_rows:
        runs.update(len(m.group(0)) for m in _RUN.finditer(page.row(y)))
    if not runs:
        raise ReaderFailure("low_confidence", "no strokes found", ocr_invocations=1)
    return runs.most_common(1)[0][0]


def _bands(ink_rows, scale):
    bands = []
    for y in ink_rows:
        if bands and y - bands[-1][1] <= 3 * scale:
            bands[-1][1] = y
        else:
            bands.append([y, y])
    return bands


def _cell(page, left, top, scale):
    """Packed glyph key for the 5x7 cell whose top-left corner is (left, top)."""
    columns = []
    half = scale // 2
    for col in range(GLYPH_WIDTH):
        bits = 0
        for row in range(GLYPH_HEIGHT):
            if page.ink(left + col * scale + half, top + row * scale + half):
                bits |= 1 << row
        columns.append(bits)
    return glyph_key(columns)


def _decode(page, x0, top, scale, cells):
    chars = []
    for index in range(cells):
        chars.append(_GLYPHS.get(_cell(page, x0 + index * (GLYPH_WIDTH + 1) * scale, top, scale)))
    return chars


def _extent(page, band):
    lefts, rights = [], []
    for y in range(band[0], band[1] + 1):
        line = page.row(y)
        if "1" in line:
            lefts.append(line.index("1"))
            rights.append(line.rindex("1"))
    return min(lefts), max(rights)


def _align(page, band, scale, left):
    """Choose the (x0, top) grid origin whose probe cells match known glyphs best."""
    best, best_score = None, -1
    for down in range(GLYPH_HEIGHT):
        top = band[0] - down * scale
        if top + GLYPH_HEIGHT * scale - 1 < band[1]:
            continue
        for back in range(GLYPH_WIDTH):
            x0 = left - back * scale
            probe = _decode(page, x0, top, scale, _PROBE_CELLS)
            score = sum(char is not None for char in probe)
            if score > best_score:
                best, best_score = (x0, top), score
    return best


def _read_line(page, band, scale):
    page.tick()
    left, right = _extent(page, band)
    origin = _align(page, band, scale, left)
    if origin is None:
        raise ReaderFailure("low_confidence", "line band is taller than one glyph row", ocr_invocations=1)
    x0, top = origin
    pitch = (GLYPH_WIDTH + 1) * scale
    cells = (right - x0) // pitch + 1
    chars = _decode(page, x0, top, scale, cells)
    if any(char is None for char in chars):
        raise ReaderFailure("low_confidence", "unrecognized glyph", ocr_invocations=1)
    text = "".join(chars).rstrip(" ")
    box = (x0, top, len(text) * pitch - scale, GLYPH_HEIGHT * scale)
    return text, box


def recognize(bitmap, time_limit=None):
    """Return ([(line_text, (x, y, w, h))], confidence) for one page bitmap."""
    deadline = None if time_limit is None else time.monotonic() + time_limit
    page = _Page(bitmap, deadline)
    page.tick()
    ink_rows = [y for y in range(bitmap.height) if bitmap.row_has_ink(y)]
    if not ink_rows:
        raise ReaderFailure("blank", "page has no ink")
    scale = _scale(page, ink_rows)
    lines = [_read_line(page, band, scale) for band in _bands(ink_rows, scale)]
    lines = [(text, box) for text, box in lines if text]
    if not lines:
        raise ReaderFailure("low_confidence", "no text lines recognized", ocr_invocations=1)
    return lines, 1.0
