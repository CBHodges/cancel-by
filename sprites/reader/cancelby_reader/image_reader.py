"""Photo/scan (PNG, JPEG, HEIC/HEIF) extraction: offline preprocess + tesseract only."""

import os

from . import ocr_preprocess, tesseract_ocr
from .errors import ReaderFailure
from .extraction import Extraction, check_text, join_parts
from .ocr import ENGINE_ENV

SUFFIXES = {"image/png": ".png", "image/jpeg": ".jpg"}


def extract(content, media, ocr_enabled, workdir):
    """OCR a standalone image once when OCR is enabled and tesseract is configured and installed."""
    if not ocr_enabled:
        raise ReaderFailure("unsupported", "image documents need OCR, which is disabled")
    if os.environ.get(ENGINE_ENV) != "tesseract" or not tesseract_ocr.available():
        raise ReaderFailure("unsupported", "no offline OCR engine for raw image files")
    prepared, suffix = ocr_preprocess.prepare_image(content, SUFFIXES[media], workdir)
    lines, _ = tesseract_ocr.recognize_file(prepared, suffix, workdir)
    text = "\n".join(line for line, _ in lines)
    joined, spans = join_parts([(1, check_text(text), None)])
    return Extraction(text=joined, spans=spans, method="ocr", engine=tesseract_ocr.ENGINE, pages=1,
                      ocr_invocations=1)
