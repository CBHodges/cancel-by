"""Selective single-page PDF rasterization via pdftoppm for mixed typed and color-scanned PDFs."""

import os
import shutil
import subprocess

from . import ocr_preprocess, tesseract_ocr
from .errors import ReaderFailure
from .limits import MAX_RASTER_SIDE, SUBPROCESS_TIMEOUT_SECONDS
from .ocr import ENGINE_ENV
from .safe_files import write_private


def available():
    """True when pdftoppm and offline tesseract are both configured and on PATH."""
    return (shutil.which("pdftoppm") is not None
            and os.environ.get(ENGINE_ENV) == "tesseract"
            and tesseract_ocr.available())


def render_page_png(content, page_number, workdir, runner=None):
    """Render one 1-based PDF page to PNG bytes inside the private job workdir."""
    source = workdir / "raster_input.pdf"
    prefix = workdir / f"raster_p{page_number}"
    write_private(source, content)
    run = runner or subprocess.run
    # -scale-to fits the page in a fixed pixel box (~360 dpi for Letter) whatever its MediaBox claims.
    cmd = ["pdftoppm", "-png", "-scale-to", str(MAX_RASTER_SIDE), "-f", str(page_number),
           "-l", str(page_number), str(source), str(prefix)]
    try:
        done = run(cmd, capture_output=True, timeout=SUBPROCESS_TIMEOUT_SECONDS, check=False)
        if done.returncode != 0:
            raise ReaderFailure("low_confidence", "pdftoppm could not render page", ocr_invocations=1)
        matches = sorted(workdir.glob(f"{prefix.name}-*.png"))
        if not matches:
            raise ReaderFailure("low_confidence", "pdftoppm produced no page image", ocr_invocations=1)
        return matches[0].read_bytes()
    except subprocess.TimeoutExpired as exc:
        raise ReaderFailure("timeout", "pdftoppm timed out", ocr_invocations=1) from exc
    except OSError as exc:
        raise ReaderFailure("unsupported", "pdftoppm could not start", ocr_invocations=1) from exc
    finally:
        source.unlink(missing_ok=True)
        for png in workdir.glob(f"{prefix.name}-*.png"):
            png.unlink(missing_ok=True)


def ocr_pdf_page(content, page_number, workdir, runner=None):
    """Rasterize one scanned PDF page, auto-rotate/enhance it and run offline tesseract."""
    png = render_page_png(content, page_number, workdir, runner=runner)
    prepared, suffix = ocr_preprocess.prepare_image(png, ".png", workdir, runner=runner)
    lines, confidence = tesseract_ocr.recognize_file(prepared, suffix, workdir, runner=runner)
    pieces, sub_spans, cursor = [], [], 0
    for text, box in lines:
        if pieces:
            pieces.append("\n")
            cursor += 1
        pieces.append(text)
        sub_spans.append((cursor, cursor + len(text), box))
        cursor += len(text)
    return "".join(pieces), sub_spans, tesseract_ocr.ENGINE, confidence
