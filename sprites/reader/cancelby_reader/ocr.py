"""OCR dispatcher: selects the offline engine and turns recognized lines into a page part."""

import os

from . import glyph_ocr, tesseract_ocr
from .limits import OCR_TIME_LIMIT_SECONDS

ENGINE_ENV = "CANCELBY_OCR_ENGINE"


def engine_name():
    """Configured engine: tesseract only when requested and installed, else the glyph engine."""
    if os.environ.get(ENGINE_ENV) == "tesseract" and tesseract_ocr.available():
        return tesseract_ocr.ENGINE
    return glyph_ocr.ENGINE


def run_page(bitmap, workdir, time_limit=None):
    """OCR one page bitmap exactly once; return (text, sub_spans, engine, confidence)."""
    engine = engine_name()
    if engine == tesseract_ocr.ENGINE:
        lines, confidence = tesseract_ocr.recognize(bitmap, workdir)
    else:
        limit = OCR_TIME_LIMIT_SECONDS if time_limit is None else time_limit
        lines, confidence = glyph_ocr.recognize(bitmap, time_limit=limit)
    pieces, sub_spans, cursor = [], [], 0
    for text, box in lines:
        if pieces:
            pieces.append("\n")
            cursor += 1
        pieces.append(text)
        sub_spans.append((cursor, cursor + len(text), box))
        cursor += len(text)
    return "".join(pieces), sub_spans, engine, confidence
