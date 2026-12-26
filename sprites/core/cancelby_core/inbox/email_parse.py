"""RFC 5322 .eml splitting (stdlib email, policy.default): headers, body text and supported attachments.

Core only separates the MIME structure here. It never interprets attachment bytes: every attachment
and the body are handed to the offline reader quarantine like any other document.
"""

import email
import re
from dataclasses import dataclass, field
from email import policy
from pathlib import PurePath

from .html_text import html_to_text

SUPPORTED_TYPES = {"application/pdf": ".pdf", "image/png": ".png", "image/jpeg": ".jpg", "image/jpg": ".jpg",
                   "text/plain": ".txt"}
SUPPORTED_SUFFIXES = (".pdf", ".png", ".jpg", ".jpeg", ".txt")
MAX_ATTACHMENTS = 20
MAX_NAME = 120


@dataclass
class Attachment:
    """One attachment's original bytes with a safe filename whose suffix names a supported type."""

    filename: str
    content_type: str
    data: bytes


@dataclass
class ParsedEmail:
    """Headers, body text (plain, or HTML stripped to text) and supported attachments of one email."""

    subject: str = ""
    sender: str = ""
    date: str = ""
    text: str = ""
    html_text: str = ""
    attachments: list = field(default_factory=list)
    skipped: list = field(default_factory=list)
    raw: bytes | None = None


def safe_filename(name, content_type, index):
    """Basename without control/path characters, suffix taken from the name or else the MIME type."""
    base = PurePath(str(name or "").replace("\\", "/")).name
    base = re.sub(r"[\x00-\x1f\x7f<>:\"|?*]+", "", base).strip(" .")[:MAX_NAME]
    suffix = PurePath(base).suffix.lower()
    if suffix in SUPPORTED_SUFFIXES:
        return base
    mapped = SUPPORTED_TYPES.get((content_type or "").lower())
    if mapped is None:
        return None
    return f"{base or f'attachment-{index}'}{mapped}"


def _header(message, name):
    try:
        return re.sub(r"\s+", " ", str(message.get(name) or "")).strip()[:300]
    except (TypeError, ValueError, IndexError):
        return ""


def skip_reason(safe, content_type, inline, count):
    """Why an attachment is not read: unsupported type, inline image (logos, signatures) or too many."""
    if safe is None:
        return "unsupported"
    if inline and (content_type or "").startswith("image/"):
        return "inline_image"
    return "too_many" if count >= MAX_ATTACHMENTS else None


def _add_attachment(parsed, part):
    name = part.get_filename() or ""
    ctype = part.get_content_type()
    safe = safe_filename(name, ctype, len(parsed.attachments) + 1)
    disposition = part.get_content_disposition()
    inline = disposition == "inline" or (disposition is None and bool(part.get("content-id")))
    reason = skip_reason(safe, ctype, inline, len(parsed.attachments))
    if reason:
        parsed.skipped.append({"name": name or ctype, "reason": reason})
        return
    data = part.get_payload(decode=True) or b""
    parsed.attachments.append(Attachment(safe, ctype, bytes(data)))


def _add_body(parsed, part, texts, htmls):
    try:
        content = part.get_content()
    except (LookupError, UnicodeError, ValueError):
        parsed.skipped.append({"name": part.get_content_type(), "reason": "undecodable"})
        return
    if part.get_content_type() == "text/plain" and isinstance(content, str):
        texts.append(content)
    elif part.get_content_type() == "text/html" and isinstance(content, str):
        htmls.append(content)


def parse_eml(data):
    """ParsedEmail for raw .eml bytes (raw bytes kept so a text/plain body is read from the original)."""
    message = email.message_from_bytes(bytes(data), policy=policy.default)
    parsed = ParsedEmail(subject=_header(message, "subject"), sender=_header(message, "from"),
                         date=_header(message, "date"), raw=bytes(data))
    texts, htmls = [], []
    for part in message.walk():
        if part.is_multipart():
            continue
        if part.get_content_disposition() == "attachment" or part.get_filename():
            _add_attachment(parsed, part)
        else:
            _add_body(parsed, part, texts, htmls)
    parsed.text = "\n\n".join(t for t in texts if t.strip())
    parsed.html_text = "\n\n".join(html_to_text(h) for h in htmls).strip()
    return parsed
