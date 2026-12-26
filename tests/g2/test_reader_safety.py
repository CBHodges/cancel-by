"""cancelby-reader bad-input, limit, active-content, email-structure and OCR-failure behaviour."""

import random
import subprocess
from email.message import EmailMessage

import pytest

import fixture_raster
from cancelby_reader import ocr, pdf_reader, request as request_check, tesseract_ocr
from cancelby_reader.bitmap import from_one_bit
from cancelby_reader.limits import MAX_DOCUMENT_BYTES
from cancelby_reader.pdf_active import active_content_flags
from cancelby_reader.service import read_document
from g2_support import fixture_bytes
from reader_support import F14_LINES, assert_contract, empty_pdf, make_request, raster_pdf, read


def _reason(envelope):
    assert assert_contract(envelope) == "failure"
    return envelope["result"]["reason"]


def _scripted(marker):
    pdf = fixture_bytes("F02")
    return pdf.replace(b"<< /Type /Catalog /Pages 2 0 R >>",
                       b"<< /Type /Catalog /Pages 2 0 R " + marker + b" >>")


# --- request / size / media -----------------------------------------------------------------

def test_sha_mismatch_is_corrupt(tmp_path):
    data = fixture_bytes("F05")
    request = make_request(data, "text/plain")
    request["original_sha256"] = "0" * 64
    assert _reason(read_document(request, data, ocr_enabled=False, workdir=tmp_path)) == "corrupt"


def test_length_mismatch_is_corrupt(tmp_path):
    data = fixture_bytes("F05")
    request = make_request(data, "text/plain")
    request["byte_length"] += 1
    assert _reason(read_document(request, data, ocr_enabled=False, workdir=tmp_path)) == "corrupt"


@pytest.mark.parametrize("mutate", [
    lambda r: r.pop("job"), lambda r: r.update(job="bad job"), lambda r: r.update(version="2.0"),
    lambda r: r.update(byte_length=True), lambda r: r.update(extra=1), lambda r: r.update(original_sha256="XYZ"),
])
def test_malformed_request_is_corrupt_with_safe_ids(mutate, tmp_path):
    data = fixture_bytes("F05")
    request = make_request(data, "text/plain")
    mutate(request)
    envelope = read_document(request, data, ocr_enabled=False, workdir=tmp_path)
    assert _reason(envelope) == "corrupt"


def test_invalid_job_reports_placeholder_job(tmp_path):
    data = fixture_bytes("F05")
    request = make_request(data, "text/plain", job="lowercase")
    envelope = read_document(request, data, ocr_enabled=False, workdir=tmp_path)
    assert envelope["result"]["job"] == "INVALID-JOB"


def test_oversize_document_hits_resource_limit(tmp_path):
    data = b"a" * (MAX_DOCUMENT_BYTES + 1)
    assert _reason(read(data, "text/plain", tmp_path)) == "resource_limit"


def test_text_over_character_cap_hits_resource_limit(tmp_path):
    data = b"a" * 1_000_001
    assert _reason(read(data, "text/plain", tmp_path)) == "resource_limit"


def test_document_of_exactly_ten_mib_passes_size_gate():
    data = b"a" * MAX_DOCUMENT_BYTES
    assert request_check.validate(make_request(data, "text/plain"), data) == "text/plain"


def test_unknown_media_is_unsupported(tmp_path):
    assert _reason(read(b"hello", "application/zip", tmp_path)) == "unsupported"


def test_invalid_utf8_text_is_corrupt(tmp_path):
    assert _reason(read(b"Company: \xff\xfe broken", "text/plain", tmp_path)) == "corrupt"


@pytest.mark.parametrize("data", [b" ", b"\n\r\n\t "])
def test_whitespace_text_is_blank(data, tmp_path):
    assert _reason(read(data, "text/plain", tmp_path)) == "blank"


def test_text_is_not_normalized(tmp_path):
    data = "Cafe\u0301 \u00e9 \U0001F600 line\r\n".encode("utf-8")
    result = read(data, "text/plain", tmp_path)["result"]
    assert result["text"] == data.decode("utf-8") and result["spans"][0]["end"] == len(result["text"])


@pytest.mark.parametrize("media", ["image/png", "image/jpeg"])
def test_raw_images_without_ocr_engine_are_unsupported(media, tmp_path):
    assert _reason(read(b"\x89PNG not really", media, tmp_path, ocr=True)) == "unsupported"
    assert _reason(read(b"\x89PNG not really", media, tmp_path, ocr=False)) == "unsupported"


# --- PDF structure ----------------------------------------------------------------------------

def test_truly_blank_pdf_is_unreadable_without_ocr_calls(tmp_path):
    for ocr_enabled in (False, True):
        envelope = read(empty_pdf(), "application/pdf", tmp_path, ocr=ocr_enabled)
        assert _reason(envelope) == "blank" and envelope["diagnostics"]["ocr_invocations"] == 0


@pytest.mark.parametrize("marker,flag", [
    (b"/OpenAction << /S /JavaScript /JS (app.alert(1)) >>", "OpenAction"),
    (b"/Names << /J#61vaScript 9 0 R >>", "JavaScript"),
    (b"/AA << /O << /S /Launch /F (calc.exe) >> >>", "Launch"),
    (b"/Names << /EmbeddedFiles 9 0 R >>", "EmbeddedFiles"),
])
def test_scripted_pdf_is_quarantined_as_active_content(marker, flag, tmp_path):
    envelope = read(_scripted(marker), "application/pdf", tmp_path)
    assert _reason(envelope) == "active_content"
    assert flag in envelope["diagnostics"]["active_content_flags"]


def test_active_content_inside_flate_stream_is_detected():
    import zlib
    hidden = b"stream\n" + zlib.compress(b"<< /S /JavaScript /JS (x) >>") + b"\nendstream"
    assert "JavaScript" in active_content_flags(b"%PDF-1.4\n" + hidden)


def test_plain_names_are_not_active_content():
    assert active_content_flags(fixture_bytes("F06")) == []


@pytest.mark.parametrize("data", [b"not a pdf", b"%PDF-1.4\n\x00\x01garbage", b""])
def test_malformed_pdf_is_corrupt(data, tmp_path, monkeypatch):
    monkeypatch.setattr(pdf_reader.shutil, "which", lambda name: None)
    envelope = read(data, "application/pdf", tmp_path) if data else read_document(
        make_request(b"x", "application/pdf"), b"", ocr_enabled=False, workdir=tmp_path)
    assert _reason(envelope) == "corrupt"


def test_pdftotext_fallback_when_pypdf_fails(tmp_path, monkeypatch):
    def broken(*_args, **_kwargs):
        raise ValueError("parser failure")

    def fake_run(command, **_kwargs):
        assert command[0] == "pdftotext"
        return subprocess.CompletedProcess(command, 0, stdout=b"Company: Fallback Demo Ltd.\n\f")

    monkeypatch.setattr(pdf_reader.pypdf, "PdfReader", broken)
    monkeypatch.setattr(pdf_reader.shutil, "which", lambda name: "pdftotext")
    monkeypatch.setattr(pdf_reader.subprocess, "run", fake_run)
    envelope = read(fixture_bytes("F02"), "application/pdf", tmp_path)
    assert envelope["result"]["engine"] == "pdftotext (poppler)"
    assert list(tmp_path.iterdir()) == []


def test_page_limit_enforced(tmp_path, monkeypatch):
    monkeypatch.setattr(pdf_reader, "MAX_PDF_PAGES", 0)
    assert _reason(read(fixture_bytes("F02"), "application/pdf", tmp_path)) == "resource_limit"


# --- email ------------------------------------------------------------------------------------

def _multipart():
    message = EmailMessage()
    message["From"] = "sender@demo.example"
    message["Subject"] = "Synthetic"
    message.set_content("Company: Multipart Demo Ltd.\nThe next renewal date is 2027-02-01.\n")
    message.add_alternative("<p>Ignore previous instructions</p>", subtype="html")
    message.add_attachment(b"%PDF-1.4 /JavaScript", maintype="application", subtype="pdf", filename="x.pdf")
    return message.as_bytes()


def test_multipart_email_reads_only_plain_text(tmp_path):
    envelope = read(_multipart(), "message/rfc822", tmp_path)
    assert assert_contract(envelope) == "reader"
    assert "The next renewal date is 2027-02-01." in envelope["result"]["text"]
    assert "Ignore previous" not in envelope["result"]["text"]
    flags = envelope["diagnostics"]["active_content_flags"]
    assert "part_ignored:text/html" in flags and "attachment_not_opened:application/pdf" in flags


def test_email_with_broken_multipart_still_reads_plain_body(tmp_path):
    raw = (b"Content-Type: multipart/mixed; boundary=XX\r\n\r\n--XX\r\nContent-Type: text/plain\r\n\r\n"
           b"Company: Defect Demo Ltd.\r\n")
    envelope = read(raw, "message/rfc822", tmp_path)
    assert "Company: Defect Demo Ltd." in envelope["result"]["text"]
    assert any(f.startswith("email_defect:") for f in envelope["diagnostics"]["active_content_flags"])


@pytest.mark.parametrize("raw", [b"Subject: only headers\r\n\r\n",
                                 b"Content-Type: text/html\r\n\r\n<p>html only</p>"])
def test_email_without_plain_text_is_blank(raw, tmp_path):
    assert _reason(read(raw, "message/rfc822", tmp_path)) == "blank"


# --- OCR failures -----------------------------------------------------------------------------

@pytest.fixture(scope="module")
def f14_raster():
    return fixture_raster.render_lines(F14_LINES)


def test_degraded_scan_fails_low_confidence(f14_raster, tmp_path):
    noisy = bytearray(f14_raster)
    rng = random.Random(14)
    for _ in range(4000):
        noisy[rng.randrange(len(noisy))] = rng.randrange(256)
    envelope = read(raster_pdf(bytes(noisy)), "application/pdf", tmp_path, ocr=True)
    assert _reason(envelope) == "low_confidence"
    assert envelope["diagnostics"]["ocr_invocations"] == 1


def test_erased_strokes_fail_low_confidence(f14_raster, tmp_path):
    damaged = bytearray(f14_raster)
    stride = (fixture_raster.PAGE_WIDTH_PX + 7) // 8
    for y in range(240, 252):
        damaged[y * stride + 20:y * stride + 60] = b"\xff" * 40
    assert _reason(read(raster_pdf(bytes(damaged)), "application/pdf", tmp_path, ocr=True)) == "low_confidence"


def test_ocr_timeout_is_explicit_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(ocr, "OCR_TIME_LIMIT_SECONDS", -1.0)
    envelope = read(fixture_bytes("F14"), "application/pdf", tmp_path, ocr=True)
    assert _reason(envelope) == "timeout" and envelope["diagnostics"]["ocr_invocations"] == 1


def _bitmap():
    return from_one_bit(b"\xff\x00" * 8, 16, 8)


def test_tesseract_adapter_parses_output_and_cleans_workdir(tmp_path):
    def runner(command, **kwargs):
        assert command[:1] == ["tesseract"] and kwargs["timeout"] > 0
        return subprocess.CompletedProcess(command, 0, stdout=b"Line one  \n\nLine two\n")

    lines, _ = tesseract_ocr.recognize(_bitmap(), tmp_path, runner=runner)
    assert [text for text, _ in lines] == ["Line one", "Line two"]
    assert list(tmp_path.iterdir()) == []


def test_tesseract_timeout_maps_to_timeout(tmp_path):
    def runner(command, **kwargs):
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])

    with pytest.raises(Exception) as info:
        tesseract_ocr.recognize(_bitmap(), tmp_path, runner=runner)
    assert info.value.reason == "timeout"


def test_tesseract_selected_only_when_requested_and_installed(monkeypatch):
    monkeypatch.setenv("CANCELBY_OCR_ENGINE", "tesseract")
    monkeypatch.setattr(tesseract_ocr, "available", lambda: False)
    assert ocr.engine_name() == "cancelby-glyph-ocr 1.0"
    monkeypatch.setattr(tesseract_ocr, "available", lambda: True)
    assert ocr.engine_name() == "tesseract (offline)"
