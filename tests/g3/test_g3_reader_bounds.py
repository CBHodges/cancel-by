"""Gate G3 (CB-05): reader decode bounds for image headers, ImageMagick, pdftoppm, pdftotext and PDF images."""

import struct
import zlib
from types import SimpleNamespace

import pytest
from pypdf.errors import LimitReachedError
from pypdf.generic import EncodedStreamObject, NameObject

from cancelby_reader import ocr_preprocess, pdf_raster, pdf_reader
from cancelby_reader.errors import ReaderFailure
from cancelby_reader.image_dims import PNG_SIGNATURE, check_image_bounds, header_dims
from cancelby_reader.limits import MAGICK_LIMITS, MAX_IMAGE_PIXELS, MAX_IMAGE_SIDE, MAX_PDF_PAGES, MAX_RASTER_SIDE
from cancelby_reader.pdf_images import bounded_data

MAGICK_KEYS = ("MAGICK_MEMORY_LIMIT", "MAGICK_MAP_LIMIT", "MAGICK_AREA_LIMIT", "MAGICK_WIDTH_LIMIT",
               "MAGICK_HEIGHT_LIMIT", "MAGICK_DISK_LIMIT", "MAGICK_TIME_LIMIT")


def _png(width, height):
    return PNG_SIGNATURE + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", width, height) + b"\x08\x00\x00\x00"


def _jpeg(width, height, sof=0xC0):
    app0 = b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00" + b"\x00" * 9
    frame = b"\xff" + bytes([sof]) + struct.pack(">HBHH", 11, 8, height, width) + b"\x01\x01\x11\x00"
    return b"\xff\xd8" + app0 + frame + b"\xff\xd9"


def _limit(fn, *args):
    with pytest.raises(ReaderFailure) as info:
        fn(*args)
    assert info.value.reason == "resource_limit"


def test_header_dims_reads_png_ihdr_and_jpeg_sof():
    assert header_dims(_png(640, 480)) == (640, 480)
    assert header_dims(_jpeg(1024, 768)) == (1024, 768)
    assert header_dims(_jpeg(300, 200, sof=0xC2)) == (300, 200)
    assert header_dims(b"GIF89a....") is None and header_dims(PNG_SIGNATURE) is None


@pytest.mark.parametrize("make", [_png, _jpeg])
def test_normal_images_are_accepted(make):
    check_image_bounds(make(2550, 3300))
    check_image_bounds(make(MAX_IMAGE_SIDE, MAX_IMAGE_PIXELS // MAX_IMAGE_SIDE))


@pytest.mark.parametrize("make", [_png, _jpeg])
@pytest.mark.parametrize("dims", [(MAX_IMAGE_SIDE + 1, 10), (10, MAX_IMAGE_SIDE + 1), (7000, 7000)])
def test_oversized_side_or_area_is_a_resource_limit(make, dims):
    assert dims[0] * dims[1] > MAX_IMAGE_PIXELS or max(dims) > MAX_IMAGE_SIDE
    _limit(check_image_bounds, make(*dims))


def test_huge_png_header_is_rejected_before_any_decoder():
    _limit(check_image_bounds, _png(0x7FFFFFFF, 0x7FFFFFFF))
    _limit(ocr_preprocess.prepare_image, _png(60000, 60000), ".png", None)


def test_magick_env_carries_every_resource_limit():
    env = ocr_preprocess.magick_env()
    for key in MAGICK_KEYS:
        assert env[key] == MAGICK_LIMITS[key]
    assert env["MAGICK_AREA_LIMIT"] == str(MAX_IMAGE_PIXELS)
    assert env["MAGICK_WIDTH_LIMIT"] == env["MAGICK_HEIGHT_LIMIT"] == str(MAX_IMAGE_SIDE)


def test_magick_step_passes_the_limited_env_to_the_runner(tmp_path):
    seen = {}

    def runner(cmd, **kwargs):
        seen.update(cmd=cmd, **kwargs)
        return SimpleNamespace(returncode=1)

    dst = tmp_path / "out.png"
    assert ocr_preprocess._magick_step("magick", tmp_path / "in", "png", ("-strip",), dst, runner) is None
    assert seen["cmd"] == ["magick", f"png:{tmp_path / 'in'}", "-strip", f"png:{dst}"]
    assert all(seen["env"][key] == MAGICK_LIMITS[key] for key in MAGICK_KEYS)


def test_pdftoppm_renders_into_a_fixed_pixel_box(tmp_path):
    seen = []

    def runner(cmd, **kwargs):
        seen.append(cmd)
        (tmp_path / "raster_p3-1.png").write_bytes(b"png")
        return SimpleNamespace(returncode=0)

    assert pdf_raster.render_page_png(b"%PDF-1.4", 3, tmp_path, runner=runner) == b"png"
    cmd = seen[0]
    assert cmd[cmd.index("-scale-to") + 1] == str(MAX_RASTER_SIDE)
    assert "-r" not in cmd and "300" not in cmd
    assert cmd[cmd.index("-f") + 1] == cmd[cmd.index("-l") + 1] == "3"


def _fake_pdftotext(monkeypatch, stdout):
    seen = []

    def run(cmd, **kwargs):
        seen.append(cmd)
        return SimpleNamespace(returncode=0, stdout=stdout)

    monkeypatch.setattr(pdf_reader.shutil, "which", lambda name: "pdftotext")
    monkeypatch.setattr(pdf_reader.subprocess, "run", run)
    return seen


def test_pdftotext_is_page_bounded_and_accepts_the_page_limit(monkeypatch, tmp_path):
    seen = _fake_pdftotext(monkeypatch, b"Cancel by notice.\f" * MAX_PDF_PAGES)
    extraction = pdf_reader._pdftotext(b"%PDF-1.4", tmp_path)
    cmd = seen[0]
    assert cmd[cmd.index("-f") + 1] == "1" and cmd[cmd.index("-l") + 1] == str(MAX_PDF_PAGES + 1)
    assert "Cancel by notice." in extraction.text and not (tmp_path / "input.pdf").exists()


def test_pdftotext_past_the_page_limit_fails_closed(monkeypatch, tmp_path):
    _fake_pdftotext(monkeypatch, b"page\f" * (MAX_PDF_PAGES + 1))
    _limit(pdf_reader._pdftotext, b"%PDF-1.4", tmp_path)


def _flate_stream(payload):
    stream = EncodedStreamObject()
    stream._data = zlib.compress(payload)
    stream[NameObject("/Filter")] = NameObject("/FlateDecode")
    return stream


def test_bounded_data_decodes_within_budget():
    assert bounded_data(_flate_stream(b"\x00" * 500), 1000) == b"\x00" * 500


def test_flate_bomb_hits_the_pypdf_limit_and_fails_closed():
    with pytest.raises(ReaderFailure) as info:
        bounded_data(_flate_stream(b"\x00" * 5_000_000), 1000)
    assert info.value.reason == "resource_limit" and isinstance(info.value.__cause__, LimitReachedError)


def test_limit_reached_and_oversized_results_are_resource_limits():
    def raises():
        raise LimitReachedError("too big")

    _limit(bounded_data, SimpleNamespace(get_data=raises), 100)
    _limit(bounded_data, SimpleNamespace(get_data=lambda: b"x" * 101), 100)


def test_malformed_stream_stays_corrupt():
    def broken():
        raise ValueError("bad filter")

    with pytest.raises(ReaderFailure) as info:
        bounded_data(SimpleNamespace(get_data=broken), 100)
    assert info.value.reason == "corrupt"
