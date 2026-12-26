"""Render fixture text into a deterministic 1-bit raster page and RunLength-encode it for PDF.

Pixels use PDF DeviceGray 1-bit convention: bit 1 is white paper, bit 0 is black ink.
"""

from font5x7 import GLYPH_HEIGHT, GLYPH_WIDTH, glyph_pixel

PAGE_WIDTH_PX = 3072
PAGE_HEIGHT_PX = 3976
SCALE = 4
LEFT_MARGIN_PX = 120
TOP_MARGIN_PX = 240
CELL_WIDTH = (GLYPH_WIDTH + 1) * SCALE
LINE_PITCH = (GLYPH_HEIGHT + 5) * SCALE


def blank_page(width=PAGE_WIDTH_PX, height=PAGE_HEIGHT_PX):
    """Return an all-white packed 1-bit page and its row stride in bytes."""
    stride = (width + 7) // 8
    return bytearray(b"\xff" * (stride * height)), stride


def _ink(page, stride, x, y):
    page[y * stride + (x >> 3)] &= ~(0x80 >> (x & 7)) & 0xFF


def _draw_char(page, stride, char, left, top):
    for col in range(GLYPH_WIDTH):
        for row in range(GLYPH_HEIGHT):
            if not glyph_pixel(char, col, row):
                continue
            for dy in range(SCALE):
                for dx in range(SCALE):
                    _ink(page, stride, left + col * SCALE + dx, top + row * SCALE + dy)


def render_lines(lines, width=PAGE_WIDTH_PX, height=PAGE_HEIGHT_PX):
    """Render text lines (printable ASCII) onto a white page; raise if text does not fit."""
    page, stride = blank_page(width, height)
    for index, line in enumerate(lines):
        top = TOP_MARGIN_PX + index * LINE_PITCH
        if LEFT_MARGIN_PX + len(line) * CELL_WIDTH > width or top + LINE_PITCH > height:
            raise ValueError(f"line {index + 1} does not fit on the raster page")
        for position, char in enumerate(line):
            if char != " ":
                _draw_char(page, stride, char, LEFT_MARGIN_PX + position * CELL_WIDTH, top)
    return bytes(page)


def _run_length(data, start):
    end = start + 1
    while end < len(data) and end - start < 128 and data[end] == data[start]:
        end += 1
    return end - start


def run_length_encode(data):
    """Encode bytes with the PDF RunLengthDecode scheme (ISO 32000-1, 7.4.5)."""
    out = bytearray()
    literal = bytearray()
    i = 0
    while i < len(data):
        run = _run_length(data, i)
        if run >= 2:
            if literal:
                out += bytes([len(literal) - 1]) + literal
                literal = bytearray()
            out += bytes([257 - run, data[i]])
            i += run
            continue
        literal.append(data[i])
        i += 1
        if len(literal) == 128:
            out += bytes([127]) + literal
            literal = bytearray()
    if literal:
        out += bytes([len(literal) - 1]) + literal
    return bytes(out + b"\x80")


def run_length_decode(data):
    """Decode PDF RunLengthDecode bytes; used by tests and verification."""
    out = bytearray()
    i = 0
    while i < len(data):
        length = data[i]
        if length == 128:
            return bytes(out)
        if length < 128:
            out += data[i + 1:i + 2 + length]
            i += length + 2
        else:
            out += bytes([data[i + 1]]) * (257 - length)
            i += 2
    raise ValueError("RunLength stream has no end-of-data marker")
