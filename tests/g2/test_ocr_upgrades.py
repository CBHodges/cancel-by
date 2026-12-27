"""Synthetic unit tests for offline OCR upgrades: HEIC detection, OSD auto-rotation and mixed-PDF rasterization."""

import subprocess
from types import SimpleNamespace

import pytest
from cancelby_reader import ocr_preprocess, pdf_raster, pdf_reader
from cancelby_reader.errors import ReaderFailure


def test_is_heif_bytes_detects_ftyp_brands():
    assert ocr_preprocess.is_heif_bytes(b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00mif1") is True
    assert ocr_preprocess.is_heif_bytes(b"\x00\x00\x00\x18ftypmif1\x00\x00\x00\x00heic") is True
    assert ocr_preprocess.is_heif_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 24) is False


def test_decode_heif_to_png_raises_unsupported_when_no_decoder(tmp_path, monkeypatch):
    monkeypatch.setattr(ocr_preprocess, "_decode_heif_cli", lambda _c, _w, runner=None: None)
    with pytest.raises(ReaderFailure) as exc:
        ocr_preprocess.decode_heif_to_png(b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00", tmp_path)
    assert exc.value.reason == "unsupported"


def test_detect_osd_rotation_parses_tesseract_output(tmp_path):
    probe = tmp_path / "scan.png"
    probe.write_bytes(b"fake")

    def fake_runner(cmd, **_kw):
        assert "--psm" in cmd and "0" in cmd
        return SimpleNamespace(returncode=0, stdout=b"Page number: 0\nRotate: 90\nScript: Latin\n", stderr=b"")

    assert ocr_preprocess.detect_osd_rotation(probe, runner=fake_runner) == 90


def test_prepare_image_applies_osd_rotation_via_cli(tmp_path, monkeypatch):
    raw = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    seen_cmds = []

    monkeypatch.setattr(ocr_preprocess.shutil, "which", lambda name: "/usr/bin/magick" if name == "magick" else None)

    def fake_runner(cmd, **_kw):
        seen_cmds.append(cmd)
        if cmd[0] == "tesseract":
            return SimpleNamespace(returncode=0, stdout=b"Rotate: 180\n", stderr=b"")
        (tmp_path / "cleaned.png").write_bytes(b"\x89PNGcleaned")
        return SimpleNamespace(returncode=0, stdout=b"", stderr=b"")

    cleaned, suffix = ocr_preprocess.prepare_image(raw, ".png", tmp_path, runner=fake_runner)
    assert suffix == ".png"
    assert cleaned == b"\x89PNGcleaned"
    assert any("-rotate" in cmd and "180" in cmd for cmd in seen_cmds)


def test_pdf_raster_ocr_pdf_page_runs_pdftoppm_and_tesseract(tmp_path):
    png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32

    def fake_runner(cmd, **_kw):
        if cmd[0] == "pdftoppm":
            out = tmp_path / "raster_p2-2.png"
            out.write_bytes(png_bytes)
            return subprocess.CompletedProcess(cmd, 0, b"", b"")
        if "--psm" in cmd and "0" in cmd:
            return subprocess.CompletedProcess(cmd, 0, b"Rotate: 0\n", b"")
        return subprocess.CompletedProcess(cmd, 0, b"Cancel 30 days before 2027-06-01\n", b"")

    text, spans, engine, _conf = pdf_raster.ocr_pdf_page(b"%PDF-1.4 fake", 2, tmp_path, runner=fake_runner)
    assert "Cancel 30 days before 2027-06-01" in text
    assert spans and "tesseract" in engine


def test_pdf_reader_uses_raster_fallback_on_color_scanned_page(tmp_path, monkeypatch):
    class FakePage:
        def __init__(self, text):
            self._text = text

        def extract_text(self):
            return self._text

    class FakeReader:
        pages = [FakePage("Page 1 typed renewal clause."), FakePage("")]

    monkeypatch.setattr(pdf_reader, "active_content_flags", lambda _c: [])
    monkeypatch.setattr(pdf_reader, "_open", lambda _c: FakeReader())

    def fake_bitmaps(_page):
        raise ReaderFailure("unsupported", "only DeviceGray 1-bit or 8-bit images are supported")

    monkeypatch.setattr(pdf_reader, "page_bitmaps", fake_bitmaps)
    monkeypatch.setattr(pdf_raster, "available", lambda: True)
    monkeypatch.setattr(
        pdf_raster,
        "ocr_pdf_page",
        lambda _c, num, _w: (f"Scanned page {num} notice 30 days.", [(0, 30, None)], "tesseract (offline)", None),
    )
    ext = pdf_reader.extract(b"%PDF-1.4 synthetic", ocr_enabled=True, workdir=tmp_path)
    assert "Page 1 typed renewal clause." in ext.text
    assert "Scanned page 2 notice 30 days." in ext.text
    assert ext.method == "mixed"
    assert ext.ocr_invocations == 1
