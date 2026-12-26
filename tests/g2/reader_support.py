"""Test helpers for cancelby-reader: request building, contract validation and synthetic PDFs."""

import hashlib
import json
from pathlib import Path

import jsonschema

import fixture_pdf
import fixture_raster
from g2_support import contract_schema
from cancelby_reader.service import read_document

MEDIA = {".txt": "text/plain", ".eml": "message/rfc822", ".pdf": "application/pdf"}
F14_LINES = [
    "SYNTHETIC DEMONSTRATION DOCUMENT - NOT A REAL CONTRACT",
    "Company: Maple Vector Demo Ltd.",
    "Document type: Subscription terms.",
    "Subscription ID: MAPLE-SCAN-14.",
    "This subscription renews automatically each year.",
    "The next renewal date is 2027-04-30.",
    "Cancellation notice must be received 30 calendar days before the renewal date.",
    "For this demonstration contract, subtract 30 days from the renewal date; do not count the renewal date as a notice day.",
]
F15_LINES = [  # synthetic clean-scan text written for this suite (mixed case, digits and punctuation)
    "SYNTHETIC DEMONSTRATION DOCUMENT - NOT A REAL CONTRACT",
    "Company: Quartz Harbor Demo Ltd.",
    "Document type: Subscription terms.",
    "Subscription ID: QUARTZ-CLEAN-15.",
    "This subscription renews automatically every calendar month on day 1.",
    "The next renewal date is 2027-03-31.",
    "Cancellation notice must be received 7 calendar days before the renewal date.",
    "For this demonstration contract, subtract 7 days from the renewal date; do not count the renewal date as a notice day.",
    "Questions: write to the billing desk, quoting reference QH-2027-0458; fax 555-0199.",
    "Pack size xyz, weight 6 kg, volume 9 L; every value above is invented.",
]


def make_request(content, media, job="JOB-TEST"):
    """Frozen input-contract request for content."""
    return {"version": "1.0", "job": job, "original_sha256": hashlib.sha256(content).hexdigest(),
            "media": media, "byte_length": len(content)}


def read(content, media, tmp_path, ocr=False, job="JOB-TEST"):
    """Run read_document on bytes and return the envelope."""
    return read_document(make_request(content, media, job), content, ocr_enabled=ocr, workdir=Path(tmp_path))


def assert_contract(envelope):
    """Validate the result against exactly one frozen contract; return 'reader' or 'failure'."""
    result = envelope["result"]
    name = "failure" if "reason" in result else "reader"
    jsonschema.Draft202012Validator(contract_schema(name)).validate(result)
    assert set(envelope["diagnostics"]) == {"ocr_invocations", "active_content_flags", "engine", "pages",
                                            "confidence"}
    if name == "reader":
        assert result["artifact_sha256"] == hashlib.sha256(result["text"].encode("utf-8")).hexdigest()
        assert_spans(result)
    return name


def assert_spans(result):
    """Spans are unique, in range and non-empty."""
    text, spans = result["text"], result["spans"]
    assert len({json.dumps(s, sort_keys=True) for s in spans}) == len(spans)
    for span in spans:
        assert 0 <= span["start"] < span["end"] <= len(text)


def scan_pdf(lines):
    """Image-only one-page PDF rendering lines in the 5x7 raster font (tests only, never in fixtures/)."""
    raster = fixture_raster.render_lines(lines)
    return raster_pdf(raster)


def raster_pdf(raster):
    """Wrap a packed 1-bit page raster as an image-only PDF."""
    encoded = fixture_raster.run_length_encode(raster)
    return fixture_pdf.image_pdf(encoded, fixture_raster.PAGE_WIDTH_PX, fixture_raster.PAGE_HEIGHT_PX)


def empty_pdf():
    """Truly blank PDF: one page, empty content stream, no text, no images."""
    objects = fixture_pdf._page_objects(b"<< >>", b"")
    return fixture_pdf._assemble(objects)


def f15_text():
    """Synthetic F15 clean-scan text (generated at test time, never stored in fixtures/)."""
    return "\n".join(F15_LINES)
