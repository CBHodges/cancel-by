"""Offline image preprocessing: HEIC/HEIF decode, OSD auto-rotation and contrast cleanup (stdlib + CLI)."""

import re
import shutil
import subprocess

from .errors import ReaderFailure
from .limits import SUBPROCESS_TIMEOUT_SECONDS
from .safe_files import write_private

HEIF_BRANDS = (b"heic", b"heix", b"hevc", b"hevx", b"mif1", b"msf1", b"avif")
ROTATE_RE = re.compile(r"Rotate:\s*(0|90|180|270)")


def is_heif_bytes(content):
    """True when raw bytes begin with an ISO BMFF ftyp box for HEIC/HEIF/AVIF."""
    head = bytes(content[:32])
    if len(head) < 12 or head[4:8] != b"ftyp":
        return False
    return any(brand in head[8:32] for brand in HEIF_BRANDS)


def _decode_heif_cli(content, workdir, runner=None):
    tool = shutil.which("heif-convert")
    if tool is None:
        return None
    src, dst = workdir / "input.heic", workdir / "decoded.png"
    write_private(src, content)
    run = runner or subprocess.run
    try:
        done = run([tool, str(src), str(dst)], capture_output=True,
                   timeout=SUBPROCESS_TIMEOUT_SECONDS, check=False)
        if done.returncode == 0 and dst.exists():
            return dst.read_bytes()
    except (subprocess.TimeoutExpired, OSError):
        return None
    finally:
        src.unlink(missing_ok=True)
        dst.unlink(missing_ok=True)
    return None


def decode_heif_to_png(content, workdir, runner=None):
    """Decode HEIC/HEIF photo bytes to PNG via offline heif-convert; fail explicitly if unavailable."""
    decoded = _decode_heif_cli(content, workdir, runner=runner)
    if decoded is not None:
        return decoded
    raise ReaderFailure("unsupported", "HEIC/HEIF photo decoding requires heif-convert")


def detect_osd_rotation(path, runner=None):
    """Ask tesseract OSD (--psm 0) for clockwise rotation degrees (0, 90, 180 or 270)."""
    if runner is None and shutil.which("tesseract") is None:
        return 0
    run = runner or subprocess.run
    try:
        done = run(["tesseract", str(path), "stdout", "--psm", "0"], capture_output=True,
                   timeout=min(15.0, SUBPROCESS_TIMEOUT_SECONDS), check=False)
    except (subprocess.TimeoutExpired, OSError):
        return 0
    combined = (done.stdout or b"") + b"\n" + (done.stderr or b"")
    match = ROTATE_RE.search(combined.decode("utf-8", errors="ignore"))
    return int(match.group(1)) if match else 0


def _enhance_cli(src, rotation, workdir, runner=None):
    tool = shutil.which("magick") or shutil.which("convert")
    if tool is None:
        return None
    dst = workdir / "cleaned.png"
    cmd = [tool, str(src), "-auto-orient"]
    if rotation in (90, 180, 270):
        cmd += ["-rotate", str(rotation)]
    cmd += ["-colorspace", "Gray", "-auto-level", "-sharpen", "0x1", str(dst)]
    run = runner or subprocess.run
    try:
        done = run(cmd, capture_output=True, timeout=SUBPROCESS_TIMEOUT_SECONDS, check=False)
        if done.returncode == 0 and dst.exists():
            return dst.read_bytes()
    except (subprocess.TimeoutExpired, OSError):
        return None
    finally:
        dst.unlink(missing_ok=True)
    return None


def prepare_image(content, suffix, workdir, runner=None):
    """Decode HEIF if needed, detect OSD rotation and enhance contrast via offline CLI tools."""
    heif = is_heif_bytes(content)
    raw = decode_heif_to_png(content, workdir, runner=runner) if heif else bytes(content)
    active_suffix = ".png" if heif else suffix
    probe = workdir / f"osd_probe{active_suffix}"
    write_private(probe, raw)
    try:
        rotation = detect_osd_rotation(probe, runner=runner)
        cleaned = _enhance_cli(probe, rotation, workdir, runner=runner)
    finally:
        probe.unlink(missing_ok=True)
    if cleaned is not None:
        return cleaned, ".png"
    return raw, active_suffix
