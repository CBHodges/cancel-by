"""cancelby-reader against the frozen fixtures: oracle quotes, F14 OCR/baseline, blank variant, F15."""

import pytest

from g2_support import fixture_bytes, fixture_path, oracle
from reader_support import F14_LINES, MEDIA, assert_contract, f15_text, read, scan_pdf

TEXT_FIXTURES = [f"F{n:02d}" for n in range(1, 14)] + ["WS01"]


@pytest.fixture(scope="module")
def f14_ocr(tmp_path_factory):
    return read(fixture_bytes("F14"), "application/pdf", tmp_path_factory.mktemp("f14"), ocr=True)


@pytest.mark.parametrize("fid", TEXT_FIXTURES)
def test_fixture_reads_to_contract_with_every_oracle_quote(fid, tmp_path):
    media = MEDIA[fixture_path(fid).suffix]
    envelope = read(fixture_bytes(fid), media, tmp_path, job=f"JOB-{fid}")
    assert assert_contract(envelope) == "reader"
    result = envelope["result"]
    assert result["method"] == "native" and envelope["diagnostics"]["ocr_invocations"] == 0
    for quote in oracle(fid).get("quotes", []):
        assert quote in result["text"]
    assert result["job"] == f"JOB-{fid}"


@pytest.mark.parametrize("fid", TEXT_FIXTURES)
def test_fixture_result_never_contains_raw_bytes_field(fid, tmp_path):
    envelope = read(fixture_bytes(fid), MEDIA[fixture_path(fid).suffix], tmp_path)
    assert "content_base64" not in envelope["result"] and "content" not in envelope["result"]


def test_plain_text_preserved_exactly(tmp_path):
    data = fixture_bytes("F05")
    result = read(data, "text/plain", tmp_path)["result"]
    assert result["text"] == data.decode("utf-8")
    assert result["spans"] == [{"page": 1, "start": 0, "end": len(result["text"])}]


def test_email_keeps_crlf_body(tmp_path):
    result = read(fixture_bytes("F03"), "message/rfc822", tmp_path)["result"]
    assert "\r\n" in result["text"] and "From:" not in result["text"]


def test_text_pdf_uses_pypdf_engine(tmp_path):
    envelope = read(fixture_bytes("F02"), "application/pdf", tmp_path)
    assert envelope["result"]["engine"].startswith("pypdf ")
    assert envelope["diagnostics"]["active_content_flags"] == []


def test_f14_baseline_profile_is_unreadable_without_ocr(tmp_path):
    envelope = read(fixture_bytes("F14"), "application/pdf", tmp_path, ocr=False)
    assert assert_contract(envelope) == "failure"
    assert envelope["result"]["reason"] == "unsupported"
    assert envelope["diagnostics"]["ocr_invocations"] == 0


def test_f14_ocr_reproduces_every_oracle_quote(f14_ocr):
    assert assert_contract(f14_ocr) == "reader"
    for quote in oracle("F14")["quotes"]:
        assert quote in f14_ocr["result"]["text"]


def test_f14_ocr_text_is_exact_page_text(f14_ocr):
    assert f14_ocr["result"]["text"] == "\n".join(F14_LINES)


def test_f14_ocr_invoked_exactly_once(f14_ocr):
    assert f14_ocr["diagnostics"]["ocr_invocations"] == oracle("F14")["fields"]["ocr_invocations"] == 1
    assert f14_ocr["result"]["method"] == "ocr"
    assert f14_ocr["result"]["engine"] == "cancelby-glyph-ocr 1.0"


def test_f14_ocr_spans_carry_pixel_boxes_per_line(f14_ocr):
    result = f14_ocr["result"]
    assert len(result["spans"]) == len(F14_LINES)
    for span, line in zip(result["spans"], F14_LINES):
        assert result["text"][span["start"]:span["end"]] == line
        assert span["page"] == 1 and len(span["box"]) == 4 and span["box"][2] > 0


def test_f14_boxes_are_ordered_top_to_bottom(f14_ocr):
    tops = [span["box"][1] for span in f14_ocr["result"]["spans"]]
    assert tops == sorted(tops) and len(set(tops)) == len(tops)


@pytest.mark.parametrize("ocr", [False, True])
def test_f14_blank_variant_stays_unreadable(ocr, tmp_path):
    envelope = read(fixture_bytes("F14_blank_variant"), "application/pdf", tmp_path, ocr=ocr)
    assert assert_contract(envelope) == "failure"
    assert envelope["result"]["reason"] == "blank"
    assert envelope["diagnostics"]["ocr_invocations"] == 0


def test_f15_clean_scan_ocr_is_exact(tmp_path):
    text = f15_text()
    envelope = read(scan_pdf(text.split("\n")), "application/pdf", tmp_path, ocr=True)
    assert assert_contract(envelope) == "reader"
    assert envelope["result"]["text"] == text
    assert envelope["result"]["method"] == "ocr"


def test_altered_digit_scan_reads_the_altered_page(tmp_path, f14_ocr):
    lines = [line.replace("2027-04-30", "2027-04-29") for line in F14_LINES]
    envelope = read(scan_pdf(lines), "application/pdf", tmp_path, ocr=True)
    assert "2027-04-29" in envelope["result"]["text"] and "2027-04-30" not in envelope["result"]["text"]
    assert envelope["result"]["artifact_sha256"] != f14_ocr["result"]["artifact_sha256"]
