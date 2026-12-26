"""Strict UTF-8 plain-text extraction that preserves the source text exactly (no normalization)."""

from .errors import ReaderFailure
from .extraction import Extraction, check_text, join_parts

ENGINE = "cancelby-plain 1.0"


def extract(content):
    """Decode strict UTF-8 and return one page-1 span covering the whole text."""
    try:
        text = bytes(content).decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ReaderFailure("corrupt", "text is not valid UTF-8") from exc
    check_text(text)
    joined, spans = join_parts([(1, text, None)])
    return Extraction(text=joined, spans=spans, method="native", engine=ENGINE, pages=1)
