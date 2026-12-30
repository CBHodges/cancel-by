"""PDF extraction: active-content gate, pypdf native text, pdftotext fallback and per-page OCR."""

import io
import logging
import shutil
import subprocess

import pypdf

from . import ocr, pdf_raster
from .errors import ReaderFailure
from .safe_files import write_private
from .extraction import Extraction, check_text, join_parts
from .limits import MAX_PDF_PAGES, SUBPROCESS_TIMEOUT_SECONDS
from .pdf_active import active_content_flags
from .pdf_images import page_bitmaps

PYPDF_ENGINE = f"pypdf {pypdf.__version__}"
PDFTOTEXT_ENGINE = "pdftotext (poppler)"
# One page past the limit is rendered so an oversized document fails closed instead of truncating.
PDFTOTEXT_ARGS = ["pdftotext", "-enc", "UTF-8", "-f", "1", "-l", str(MAX_PDF_PAGES + 1)]
logging.getLogger("pypdf").setLevel(logging.ERROR)


def _open(content):
    if not bytes(content[:1024]).lstrip().startswith(b"%PDF-"):
        raise ReaderFailure("corrupt", "missing PDF header")
    reader = pypdf.PdfReader(io.BytesIO(bytes(content)), strict=False)
    if len(reader.pages) > MAX_PDF_PAGES:
        raise ReaderFailure("resource_limit", "too many pages")
    return reader


def _pdftotext(content, workdir):
    if shutil.which("pdftotext") is None:
        raise ReaderFailure("corrupt", "PDF could not be parsed")
    source = workdir / "input.pdf"
    write_private(source, content)
    try:
        done = subprocess.run(PDFTOTEXT_ARGS + [str(source), "-"], capture_output=True,
                              timeout=SUBPROCESS_TIMEOUT_SECONDS, check=False)
    except subprocess.TimeoutExpired as exc:
        raise ReaderFailure("timeout", "pdftotext timed out") from exc
    finally:
        source.unlink(missing_ok=True)
    if done.returncode != 0:
        raise ReaderFailure("corrupt", "PDF could not be parsed")
    if done.stdout.count(b"\f") > MAX_PDF_PAGES:
        raise ReaderFailure("resource_limit", "too many pages")
    pages = done.stdout.decode("utf-8", errors="strict").split("\f")
    parts = [(n, t, None) for n, t in enumerate(pages, start=1) if t.strip()]
    if not parts:
        raise ReaderFailure("blank", "no text layer")
    text, spans = join_parts(parts)
    return Extraction(text=check_text(text), spans=spans, method="native", engine=PDFTOTEXT_ENGINE,
                      pages=len(pages))


def _guarded(engine_call, *args):
    try:
        return engine_call(*args)
    except ReaderFailure:
        raise
    except Exception as exc:  # an engine defect must never fall through to another parser
        raise ReaderFailure("low_confidence", "OCR engine error", ocr_invocations=1) from exc


def _raster_fallback(content, number, ocr_enabled, workdir, state):
    if not ocr_enabled:
        state["image_only_pages"] += 1
        return None
    state["ocr_invocations"] += 1
    page_text, sub_spans, engine, confidence = _guarded(pdf_raster.ocr_pdf_page, content, number, workdir)
    state["engines"].add(engine)
    state["confidence"] = confidence
    state["methods"].add("ocr")
    return (number, page_text, sub_spans)


def _page_part(content, number, page, ocr_enabled, workdir, state):
    text = page.extract_text() or ""
    if text.strip():
        state["methods"].add("native")
        state["engines"].add(PYPDF_ENGINE)
        return (number, text, None)
    try:
        inked = [bitmap for bitmap in page_bitmaps(page) if bitmap.has_ink()]
    except ReaderFailure as failure:
        if failure.reason == "unsupported" and (not ocr_enabled or pdf_raster.available()):
            return _raster_fallback(content, number, ocr_enabled, workdir, state)
        raise
    if not inked:
        return None
    if not ocr_enabled:
        state["image_only_pages"] += 1
        return None
    texts, sub_spans, offset = [], [], 0
    for bitmap in inked:
        state["ocr_invocations"] += 1
        page_text, spans, engine, confidence = _guarded(ocr.run_page, bitmap, workdir)
        state["engines"].add(engine)
        state["confidence"] = confidence
        if texts:
            texts.append("\n")
            offset += 1
        texts.append(page_text)
        sub_spans += [(s + offset, e + offset, box) for s, e, box in spans]
        offset += len(page_text)
    state["methods"].add("ocr")
    return (number, "".join(texts), sub_spans)


def _collect(content, reader, ocr_enabled, workdir):
    state = {"methods": set(), "engines": set(), "ocr_invocations": 0, "image_only_pages": 0,
             "confidence": None}
    parts = []
    for number, page in enumerate(reader.pages, start=1):
        try:
            part = _page_part(content, number, page, ocr_enabled, workdir, state)
        except ReaderFailure as failure:
            failure.ocr_invocations = max(failure.ocr_invocations, state["ocr_invocations"])
            raise
        if part is not None:
            parts.append(part)
    return parts, state


def _finish(parts, state, page_count):
    if state["image_only_pages"]:
        raise ReaderFailure("unsupported", "image-only pages need OCR, which is disabled")
    if not parts:
        raise ReaderFailure("blank", "no text and no inked images", ocr_invocations=state["ocr_invocations"])
    text, spans = join_parts(parts)
    methods = state["methods"]
    method = "mixed" if len(methods) > 1 else next(iter(methods))
    return Extraction(text=check_text(text), spans=spans, method=method,
                      engine=" + ".join(sorted(state["engines"])), pages=page_count,
                      ocr_invocations=state["ocr_invocations"], confidence=state["confidence"])


def extract(content, ocr_enabled, workdir):
    """Extract a PDF after the static active-content gate; never executes document content."""
    flags = active_content_flags(content)
    if flags:
        raise ReaderFailure("active_content", "PDF declares active content", flags=flags)
    try:
        reader = _open(content)
        parts, state = _collect(content, reader, ocr_enabled, workdir)
    except ReaderFailure:
        raise
    except Exception:  # pypdf raises many parser-specific types for malformed files
        return _pdftotext(content, workdir)
    return _finish(parts, state, len(reader.pages))
