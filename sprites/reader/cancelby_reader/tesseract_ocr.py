"""Optional offline tesseract adapter: input file in the job workdir, bounded subprocess, no network."""

import shutil
import subprocess

from .bitmap import to_pbm
from .errors import ReaderFailure
from .limits import SUBPROCESS_TIMEOUT_SECONDS
from .safe_files import write_private

ENGINE = "tesseract (offline)"


def available():
    """True when a tesseract binary is on PATH."""
    return shutil.which("tesseract") is not None


def _run(path, runner):
    runner = runner or subprocess.run
    command = ["tesseract", str(path), "stdout", "--psm", "6"]
    try:
        return runner(command, capture_output=True, timeout=SUBPROCESS_TIMEOUT_SECONDS, check=False)
    except subprocess.TimeoutExpired as exc:
        raise ReaderFailure("timeout", "tesseract timed out", ocr_invocations=1) from exc
    except OSError as exc:
        raise ReaderFailure("unsupported", "tesseract could not start", ocr_invocations=1) from exc


def _lines_from(path, runner, box):
    try:
        completed = _run(path, runner)
    finally:
        path.unlink(missing_ok=True)
    if completed.returncode != 0:
        raise ReaderFailure("low_confidence", "tesseract failed", ocr_invocations=1)
    try:
        output = completed.stdout.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ReaderFailure("low_confidence", "tesseract output is not UTF-8", ocr_invocations=1) from exc
    lines = [(line.rstrip(), box) for line in output.splitlines() if line.strip()]
    if not lines:
        raise ReaderFailure("low_confidence", "tesseract found no text", ocr_invocations=1)
    return lines, None


def recognize(bitmap, workdir, runner=None):
    """Return ([(line_text, page_box)], None) from tesseract output for one page bitmap."""
    path = workdir / "page.pbm"
    write_private(path, to_pbm(bitmap))
    return _lines_from(path, runner, (0, 0, bitmap.width, bitmap.height))


def recognize_file(content, suffix, workdir, runner=None):
    """OCR a raw PNG/JPEG file written only inside the job workdir (no page box is known)."""
    path = workdir / f"image{suffix}"
    write_private(path, content)
    return _lines_from(path, runner, None)
