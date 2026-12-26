"""Packed 1-bit page bitmap (1 = ink) built from PDF image XObject samples; no imaging libraries."""

from dataclasses import dataclass

from .errors import ReaderFailure
from .limits import MAX_IMAGE_PIXELS


@dataclass
class Bitmap:
    """Row-major packed bitmap where a set bit means ink (MSB is the leftmost pixel)."""

    width: int
    height: int
    rows: list

    def ink(self, x, y):
        """True when pixel (x, y) is ink; out-of-range pixels are paper."""
        if x < 0 or y < 0 or x >= self.width or y >= self.height:
            return False
        return bool(self.rows[y][x >> 3] & (0x80 >> (x & 7)))

    def row_has_ink(self, y):
        """True when any pixel on row y is ink."""
        return any(self.rows[y])

    def has_ink(self):
        """True when the bitmap contains any ink at all."""
        return any(any(row) for row in self.rows)


def _mask_tail(row, width):
    extra = len(row) * 8 - width
    if extra:
        row[-1] &= (0xFF << extra) & 0xFF
    return bytes(row)


def from_one_bit(data, width, height, white_is_one=True):
    """Bitmap from packed 1-bit samples; PDF DeviceGray default decode means bit 1 is white."""
    stride = (width + 7) // 8
    if len(data) < stride * height:
        raise ReaderFailure("corrupt", "image data is shorter than its dimensions")
    rows = []
    for y in range(height):
        row = bytearray(data[y * stride:(y + 1) * stride])
        if white_is_one:
            row = bytearray(b ^ 0xFF for b in row)
        rows.append(_mask_tail(row, width))
    return Bitmap(width, height, rows)


def from_gray8(data, width, height, threshold=128):
    """Bitmap from 8-bit gray samples (dark pixels below threshold become ink)."""
    if len(data) < width * height:
        raise ReaderFailure("corrupt", "image data is shorter than its dimensions")
    rows = []
    for y in range(height):
        row = bytearray((width + 7) // 8)
        for x, value in enumerate(data[y * width:(y + 1) * width]):
            if value < threshold:
                row[x >> 3] |= 0x80 >> (x & 7)
        rows.append(bytes(row))
    return Bitmap(width, height, rows)


def check_pixels(width, height):
    """Bound image size before decoding."""
    if width < 1 or height < 1:
        raise ReaderFailure("corrupt", "image has no pixels")
    if width * height > MAX_IMAGE_PIXELS:
        raise ReaderFailure("resource_limit", "image exceeds the pixel limit")


def to_pbm(bitmap):
    """Binary PBM (P4) bytes; PBM uses bit 1 for black, matching this bitmap's ink bits."""
    header = b"P4\n%d %d\n" % (bitmap.width, bitmap.height)
    return header + b"".join(bitmap.rows)
