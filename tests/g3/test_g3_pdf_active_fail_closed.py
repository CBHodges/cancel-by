"""Gate G3 (CB-04): the PDF active-content scan fails closed when Flate streams exceed the inflate budget."""

import zlib

import pytest

from cancelby_reader import pdf_active
from cancelby_reader.errors import ReaderFailure


def _pdf(*payloads, cut=0):
    """A PDF-ish byte string holding one Flate stream per payload (optionally with trailing bytes cut)."""
    body = b"%PDF-1.4\n"
    for payload in payloads:
        packed = zlib.compress(payload, 9)
        body += b"1 0 obj\n<< /Filter /FlateDecode >>\nstream\n" + packed[:len(packed) - cut] + b"endstream\n"
    return body


def _fails_closed(data):
    with pytest.raises(ReaderFailure) as info:
        pdf_active.active_content_flags(data)
    assert info.value.reason == "resource_limit"


def test_streams_within_budget_are_scanned(monkeypatch):
    monkeypatch.setattr(pdf_active, "MAX_INFLATED_BYTES", 10_000)
    assert pdf_active.active_content_flags(_pdf(b"<< /S /JavaScript >>", b"plain text")) == ["JavaScript"]
    assert pdf_active.active_content_flags(_pdf(b"plain text")) == []


def test_single_stream_over_budget_fails_closed(monkeypatch):
    monkeypatch.setattr(pdf_active, "MAX_INFLATED_BYTES", 1_000)
    _fails_closed(_pdf(b"\x00" * 5_000 + b"/JavaScript"))


def test_name_hidden_after_budget_is_never_silently_passed(monkeypatch):
    monkeypatch.setattr(pdf_active, "MAX_INFLATED_BYTES", 1_000)
    _fails_closed(_pdf(b"\x00" * 600, b"\x00" * 600, b"/OpenAction"))


def test_remaining_streams_after_exhausted_budget_fail_closed(monkeypatch):
    monkeypatch.setattr(pdf_active, "MAX_INFLATED_BYTES", 1_000)
    _fails_closed(_pdf(b"\x00" * 1_000, b"/Launch"))


def test_trailerless_stream_ending_at_the_budget_fails_closed(monkeypatch):
    """All input consumed but a match copy still pending: no unconsumed tail, yet output stopped at the budget."""
    raw = b"vaScript" + bytes(range(60, 120)) + b"/JavaScript"
    monkeypatch.setattr(pdf_active, "MAX_INFLATED_BYTES", len(raw) - 3)
    _fails_closed(_pdf(raw, cut=5))


def test_default_budget_is_twenty_mebibytes():
    assert pdf_active.MAX_INFLATED_BYTES == 20 * 1024 * 1024
