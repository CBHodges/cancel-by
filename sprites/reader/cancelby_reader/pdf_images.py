"""Decode a PDF page's image XObjects into bitmaps (1-bit and 8-bit DeviceGray only)."""

from . import bitmap as bm
from .errors import ReaderFailure


def _images(page):
    resources = page.get("/Resources") or {}
    xobjects = resources.get("/XObject") or {}
    for name in sorted(xobjects):
        obj = xobjects[name].get_object()
        if obj.get("/Subtype") == "/Image":
            yield obj


def _decode_inverted(obj):
    decode = obj.get("/Decode")
    return decode is not None and [float(v) for v in decode] == [1.0, 0.0]


def to_bitmap(obj):
    """Bitmap for one image XObject; other colour models are unsupported without an imaging library."""
    width, height = int(obj.get("/Width", 0)), int(obj.get("/Height", 0))
    bm.check_pixels(width, height)
    bits = int(obj.get("/BitsPerComponent", 0))
    if obj.get("/ColorSpace") != "/DeviceGray" or bits not in (1, 8) or obj.get("/ImageMask"):
        raise ReaderFailure("unsupported", "only DeviceGray 1-bit or 8-bit images are supported")
    try:
        data = obj.get_data()
    except Exception as exc:  # pypdf raises many filter-specific types for malformed streams
        raise ReaderFailure("corrupt", "image stream could not be decoded") from exc
    if bits == 1:
        return bm.from_one_bit(data, width, height, white_is_one=not _decode_inverted(obj))
    return bm.from_gray8(data, width, height)


def page_bitmaps(page):
    """All decoded image bitmaps on a page (possibly empty)."""
    return [to_bitmap(obj) for obj in _images(page)]
