"""Offline image preprocessing: HEIC/HEIF decode, OSD auto-rotation and contrast cleanup (stdlib + CLI)."""

import os
import re
import shutil
import subprocess

from .errors import ReaderFailure
from .image_dims import check_image_bounds
from .limits import MAGICK_LIMITS, SUBPROCESS_TIMEOUT_SECONDS
from .safe_files import write_private

HEIF_BRANDS = (b"heic", b"heix", b"hevc", b"hevx", b"mif1", b"msf1", b"avif")
ROTATE_RE = re.compile(r"Rotate:\s*(0|90|180|270)\b")
OSD_TIMEOUT_SECONDS = min(15.0, SUBPROCESS_TIMEOUT_SECONDS)
CLEANUP_ARGS = ("-auto-orient", "-colorspace", "Gray", "-auto-level", "-sharpen", "0x1")


def is_heif_bytes(content):
    """True when raw bytes begin with an ISO BMFF ftyp box for HEIC/HEIF/AVIF."""
    head = bytes(content[:32])
    if len(head) < 12 or head[4:8] != b"ftyp":
        return False
    return any(brand in head[8:32] for brand in HEIF_BRANDS)


def _coder(content):
    """Explicit ImageMagick coder for verified PNG/JPEG magic bytes, else None (never sniff)."""
    head = bytes(content[:8])
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    return None


def magick_env():
    """Process env plus ImageMagick resource limits; env vars apply before the input is decoded."""
    return {**os.environ, **MAGICK_LIMITS}


def _run_cli(cmd, dst, runner, timeout=SUBPROCESS_TIMEOUT_SECONDS, env=None):
    """Run one bounded offline CLI step and return dst bytes on success, else None; dst never lingers."""
    run = runner or subprocess.run
    try:
        done = run(cmd, capture_output=True, timeout=timeout, check=False, env=env)
        return dst.read_bytes() if done.returncode == 0 and dst.exists() else None
    except (subprocess.TimeoutExpired, OSError):
        return None
    finally:
        dst.unlink(missing_ok=True)


def _decode_heif_cli(content, workdir, runner=None):
    tool = shutil.which("heif-convert")
    if tool is None:
        return None
    src, dst = workdir / "input.heic", workdir / "decoded.png"
    write_private(src, content)
    try:
        return _run_cli([tool, str(src), str(dst)], dst, runner)
    finally:
        src.unlink(missing_ok=True)


def decode_heif_to_png(content, workdir, runner=None):
    """Decode HEIC/HEIF photo bytes to PNG via offline heif-convert; fail explicitly if unavailable."""
    decoded = _decode_heif_cli(content, workdir, runner=runner)
    if decoded is None or _coder(decoded) != "png":
        raise ReaderFailure("unsupported", "HEIC/HEIF photo decoding requires heif-convert")
    return decoded


def detect_osd_rotation(path, runner=None):
    """Ask tesseract OSD (--psm 0) for clockwise rotation degrees (0, 90, 180 or 270)."""
    if runner is None and shutil.which("tesseract") is None:
        return 0
    run = runner or subprocess.run
    try:
        done = run(["tesseract", str(path), "stdout", "--psm", "0"], capture_output=True,
                   timeout=OSD_TIMEOUT_SECONDS, check=False)
    except (subprocess.TimeoutExpired, OSError):
        return 0
    combined = (done.stdout or b"") + b"\n" + (done.stderr or b"")
    match = ROTATE_RE.search(combined.decode("utf-8", errors="ignore"))
    return int(match.group(1)) if match else 0


def _magick_tool():
    """ImageMagick binary; legacy `convert` only off Windows, where it names a disk utility."""
    if shutil.which("magick"):
        return shutil.which("magick")
    return None if os.name == "nt" else shutil.which("convert")


def _magick_step(tool, src, coder, args, dst, runner):
    return _run_cli([tool, f"{coder}:{src}", *args, f"png:{dst}"], dst, runner, env=magick_env())


def _clean_and_rotate(tool, raw, coder, workdir, runner):
    """EXIF-orient + grayscale/contrast cleanup first, then OSD on the upright pixels, then rotate."""
    probe = workdir / f"osd_probe.{coder}"
    write_private(probe, raw)
    try:
        cleaned = _magick_step(tool, probe, coder, CLEANUP_ARGS, workdir / "cleaned.png", runner)
    finally:
        probe.unlink(missing_ok=True)
    if cleaned is None:
        return None
    probe = workdir / "osd_probe.png"
    write_private(probe, cleaned)
    try:
        rotation = detect_osd_rotation(probe, runner=runner)
        if rotation:
            rotated = _magick_step(tool, probe, "png", ("-rotate", str(rotation)),
                                   workdir / "rotated.png", runner)
            cleaned = rotated or cleaned
    finally:
        probe.unlink(missing_ok=True)
    return cleaned


def prepare_image(content, suffix, workdir, runner=None):
    """Decode HEIF if needed, bound its pixels, then auto-orient, enhance and OSD-rotate via offline CLI tools."""
    heif = is_heif_bytes(content)
    raw = decode_heif_to_png(content, workdir, runner=runner) if heif else bytes(content)
    active_suffix = ".png" if heif else suffix
    check_image_bounds(raw)
    tool = _magick_tool()
    coder = _coder(raw)
    if tool is None or coder is None:
        return raw, active_suffix
    cleaned = _clean_and_rotate(tool, raw, coder, workdir, runner)
    return (cleaned, ".png") if cleaned is not None else (raw, active_suffix)
