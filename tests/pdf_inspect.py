"""Independent minimal PDF inspection for fixture tests (structure, text runs, image stream)."""

import re

from fixture_raster import run_length_decode

_TJ = re.compile(rb"\(((?:\\.|[^\\)])*)\) Tj")
_IMAGE = re.compile(rb"/Subtype /Image /Width (\d+) /Height (\d+).*?/Length (\d+) >>\nstream\n", re.DOTALL)


def xref_is_consistent(data):
    """True when startxref points at the xref table and every entry points at its object."""
    tail = data[data.rindex(b"startxref"):].split()
    xref_at = int(tail[1])
    if not data.startswith(b"%PDF-1.") or not data.rstrip().endswith(b"%%EOF"):
        return False
    if data[xref_at:xref_at + 4] != b"xref":
        return False
    lines = data[xref_at:].split(b"\n")
    count = int(lines[1].split()[1])
    for number in range(1, count):
        offset = int(lines[2 + number].split()[0])
        if not data[offset:].startswith(b"%d 0 obj" % number):
            return False
    return True


def text_runs(data):
    """Decoded strings of every `(...) Tj` operator, in order."""
    def unescape(raw):
        return re.sub(rb"\\(.)", rb"\1", raw).decode("latin-1")
    return [unescape(m.group(1)) for m in _TJ.finditer(data)]


def image_streams(data):
    """[(width, height, decoded 1-bit raster)] for every image XObject."""
    images = []
    for match in _IMAGE.finditer(data):
        width, height, length = (int(g) for g in match.groups())
        raw = data[match.end():match.end() + length]
        images.append((width, height, run_length_decode(raw)))
    return images


def ink_pixels(width, height, raster):
    """Number of black pixels (bit value 0) inside the image width, ignoring row padding."""
    stride = (width + 7) // 8
    if len(raster) != stride * height:
        raise ValueError("raster size does not match its dimensions")
    zeros = [8 - bin(value).count("1") for value in range(256)]
    total = sum(zeros[b] for b in raster)
    pad_bits = stride * 8 - width
    if pad_bits:
        pad_mask = (1 << pad_bits) - 1
        total -= sum(zeros[raster[y * stride + stride - 1] | (0xFF ^ pad_mask)] for y in range(height))
    return total
