"""RFC 5322 email extraction: text/plain parts only; HTML and attachments are flagged, never opened."""

import email
from email import policy

from .errors import ReaderFailure
from .extraction import Extraction, check_text, join_parts

ENGINE = "cancelby-email 1.0 (python email)"


def _part_flags(part):
    ctype = part.get_content_type()
    if part.get_content_disposition() == "attachment" or part.get_filename():
        return [f"attachment_not_opened:{ctype}"]
    if ctype != "text/plain":
        return [f"part_ignored:{ctype}"]
    return []


def _collect(message):
    texts, flags = [], []
    for part in message.walk():
        if part.is_multipart():
            continue
        skip = _part_flags(part)
        if skip:
            flags += skip
            continue
        try:
            texts.append(part.get_content())
        except (LookupError, UnicodeError, ValueError):
            flags.append("undecodable_text_part")
    return texts, flags


def extract(content):
    """Parse the message with the stdlib parser and return its text/plain bodies (CRLF preserved)."""
    try:
        message = email.message_from_bytes(bytes(content), policy=policy.default)
        texts, flags = _collect(message)
    except (TypeError, ValueError, IndexError) as exc:
        raise ReaderFailure("corrupt", "email could not be parsed") from exc
    flags += [f"email_defect:{type(d).__name__}" for d in message.defects]
    texts = [t for t in texts if isinstance(t, str) and t.strip()]
    if not texts:
        reason = "corrupt" if "undecodable_text_part" in flags else "blank"
        raise ReaderFailure(reason, "no readable text/plain body", flags=flags)
    joined, spans = join_parts([(index, text, None) for index, text in enumerate(texts, start=1)])
    check_text(joined)
    return Extraction(text=joined, spans=spans, method="native", engine=ENGINE, pages=len(texts),
                      flags=flags)
