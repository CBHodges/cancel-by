"""Decode a PDF page's image XObjects into bitmaps (1-bit and 8-bit DeviceGray only)."""

import pypdf
from pypdf.errors import LimitReachedError

from . import bitmap as bm
from .errors import ReaderFailure
from .limits import MAX_IMAGE_STREAM_SLACK

DECODE_LIMIT_FIELDS = ("zlib_maximum_output_length", "lzw_maximum_output_length",
                       "run_length_maximum_output_length", "jbig2_maximum_output_length",
                       "brotli_maximum_output_length", "ascii85_maximum_output_length",
                       "array_based_stream_maximum_output_length", "image_maximum_buffer_size")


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


def expected_bytes(width, height, bits):
    """Decoded sample bytes a DeviceGray image of this size needs (rows are byte-aligned)."""
    return ((width * bits + 7) // 8) * height


def bounded_data(obj, limit):
    """Decode an image stream with every pypdf output limit capped at ``limit`` bytes (fail closed)."""
    caps = {field: limit for field in DECODE_LIMIT_FIELDS}
    try:
        with pypdf.apply_configuration(stream_decoding_work_maximum_length=limit * 4, **caps):
            data = obj.get_data()
    except LimitReachedError as exc:
        raise ReaderFailure("resource_limit", "image stream exceeds its decode budget") from exc
    except Exception as exc:  # pypdf raises many filter-specific types for malformed streams
        raise ReaderFailure("corrupt", "image stream could not be decoded") from exc
    if len(data) > limit:
        raise ReaderFailure("resource_limit", "image stream exceeds its decode budget")
    return data


def to_bitmap(obj):
    """Bitmap for one image XObject; other colour models are unsupported without an imaging library."""
    width, height = int(obj.get("/Width", 0)), int(obj.get("/Height", 0))
    bm.check_pixels(width, height)
    bits = int(obj.get("/BitsPerComponent", 0))
    if obj.get("/ColorSpace") != "/DeviceGray" or bits not in (1, 8) or obj.get("/ImageMask"):
        raise ReaderFailure("unsupported", "only DeviceGray 1-bit or 8-bit images are supported")
    data = bounded_data(obj, expected_bytes(width, height, bits) + MAX_IMAGE_STREAM_SLACK)
    if bits == 1:
        return bm.from_one_bit(data, width, height, white_is_one=not _decode_inverted(obj))
    return bm.from_gray8(data, width, height)


def page_bitmaps(page):
    """All decoded image bitmaps on a page (possibly empty)."""
    return [to_bitmap(obj) for obj in _images(page)]
