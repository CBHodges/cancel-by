"""Exact quote proof: case-sensitive substring search over immutable artifact text with offset proof."""

from dataclasses import dataclass

from .offsets import has_lone_surrogate, span_to_utf16, utf16_to_cp


class QuoteError(ValueError):
    """Quote rejection with a stable error code."""

    def __init__(self, code, detail=""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code


@dataclass(frozen=True)
class QuoteProof:
    """One exact occurrence: half-open code-point and UTF-16 ranges plus occurrence identity."""

    quote: str
    start: int
    end: int
    utf16_start: int
    utf16_end: int
    occurrence: int
    occurrences: int


def find_occurrences(text, quote):
    """Every (start, end) code-point range where quote occurs exactly, overlaps included."""
    found, cursor = [], text.find(quote)
    while quote and cursor != -1:
        found.append((cursor, cursor + len(quote)))
        cursor = text.find(quote, cursor + 1)
    return found


def prove(text, quote, occurrence=None):
    """Prove an exact quote; no normalisation, case folding, trimming or fuzzy matching."""
    if not isinstance(quote, str) or not quote.strip():
        raise QuoteError("empty_quote")
    if has_lone_surrogate(quote) or has_lone_surrogate(text):
        raise QuoteError("invalid_text", "lone surrogate")
    found = find_occurrences(text, quote)
    if not found:
        raise QuoteError("quote_absent")
    if occurrence is None and len(found) > 1:
        raise QuoteError("ambiguous_occurrence", f"{len(found)} occurrences")
    index = 0 if occurrence is None else occurrence
    if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < len(found):
        raise QuoteError("occurrence_out_of_range")
    start, end = found[index]
    u_start, u_end = span_to_utf16(text, start, end)
    if text[start:end] != quote or utf16_to_cp(text, u_start) != start or utf16_to_cp(text, u_end) != end:
        raise QuoteError("offset_proof_failed")
    return QuoteProof(quote, start, end, u_start, u_end, index, len(found))


def prove_utf16(text, quote, utf16_start, utf16_end):
    """Verify a quote claimed at UTF-16 offsets (e.g. from a browser) maps to the exact same text."""
    start, end = utf16_to_cp(text, utf16_start), utf16_to_cp(text, utf16_end)
    if text[start:end] != quote:
        raise QuoteError("offset_mismatch")
    matches = find_occurrences(text, quote)
    return QuoteProof(quote, start, end, utf16_start, utf16_end, matches.index((start, end)), len(matches))


def locate(spans, proof):
    """Contract locator {page,start,end[,box]} for a proof; the quote must sit inside one span."""
    for span in spans:
        if span["start"] <= proof.start and proof.end <= span["end"]:
            locator = {"page": span["page"], "start": proof.start, "end": proof.end}
            if "box" in span:
                locator["box"] = list(span["box"])
            return locator
    raise QuoteError("out_of_range_span", "quote is not inside a reader span")
