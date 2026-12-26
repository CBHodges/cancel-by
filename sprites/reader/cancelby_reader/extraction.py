"""Extraction value object plus helpers that join page texts into code-point spans."""

from dataclasses import dataclass, field

from .errors import ReaderFailure
from .limits import MAX_TEXT_CHARS, PAGE_SEPARATOR


@dataclass
class Extraction:
    """Extracted text with zero-based, end-exclusive Unicode code-point spans."""

    text: str
    spans: list
    method: str
    engine: str
    pages: int = 1
    ocr_invocations: int = 0
    confidence: float | None = None
    flags: list = field(default_factory=list)


def check_text(text):
    """Reject blank or oversize text before it becomes an artifact."""
    if not text.strip():
        raise ReaderFailure("blank", "no readable text")
    if len(text) > MAX_TEXT_CHARS:
        raise ReaderFailure("resource_limit", "text exceeds 1,000,000 characters")
    return text


def join_parts(parts):
    """Join (page, text, sub_spans) parts with PAGE_SEPARATOR; return (text, spans).

    sub_spans is None (one span covering the part) or a list of (start, end, box) relative offsets.
    """
    pieces, spans, cursor = [], [], 0
    for page, text, sub_spans in parts:
        if pieces:
            pieces.append(PAGE_SEPARATOR)
            cursor += len(PAGE_SEPARATOR)
        pieces.append(text)
        for start, end, box in sub_spans if sub_spans is not None else [(0, len(text), None)]:
            if end > start:
                span = {"page": page, "start": cursor + start, "end": cursor + end}
                if box is not None:
                    span["box"] = list(box)
                spans.append(span)
        cursor += len(text)
    return "".join(pieces), spans
