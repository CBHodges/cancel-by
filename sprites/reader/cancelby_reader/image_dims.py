"""Stdlib PNG/JPEG header sniffing that bounds pixel dimensions before any decoder runs."""

import struct

from .errors import ReaderFailure
from .limits import MAX_IMAGE_PIXELS, MAX_IMAGE_SIDE

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_JPEG_STANDALONE = frozenset({0x01, 0xD8, *range(0xD0, 0xD8)})
_JPEG_SOF = frozenset({*range(0xC0, 0xD0)}) - {0xC4, 0xC8, 0xCC}


def _png_dims(data):
    if len(data) < 24 or data[12:16] != b"IHDR":
        return None
    return struct.unpack(">II", data[16:24])


def _jpeg_dims(data):
    pos = 2
    while pos + 4 <= len(data):
        if data[pos] != 0xFF:
            return None
        marker = data[pos + 1]
        if marker == 0xFF:
            pos += 1
            continue
        if marker in _JPEG_STANDALONE:
            pos += 2
            continue
        (length,) = struct.unpack(">H", data[pos + 2:pos + 4])
        if length < 2:
            return None
        if marker in _JPEG_SOF:
            if pos + 9 > len(data):
                return None
            height, width = struct.unpack(">HH", data[pos + 5:pos + 9])
            return width, height
        pos += 2 + length
    return None


def header_dims(content):
    """(width, height) from a PNG IHDR or JPEG SOF header, or None when not found."""
    data = bytes(content)
    if data.startswith(PNG_SIGNATURE):
        return _png_dims(data)
    if data.startswith(b"\xff\xd8\xff"):
        return _jpeg_dims(data)
    return None


def check_image_bounds(content):
    """Reject a PNG/JPEG whose declared size exceeds the side or pixel limits (decompression bomb)."""
    dims = header_dims(content)
    if dims is None:
        return
    width, height = dims
    if width > MAX_IMAGE_SIDE or height > MAX_IMAGE_SIDE or width * height > MAX_IMAGE_PIXELS:
        raise ReaderFailure("resource_limit", "image exceeds the pixel limit")
