"""Minimal multipart/form-data parsing with the standard library (no extra dependency for voice uploads)."""

from email.parser import BytesParser
from email.policy import HTTP


class FormError(ValueError):
    """The request body is not a usable multipart/form-data payload."""


def parse(content_type, body):
    """{field name: (filename or None, content type, bytes)} for a multipart/form-data body."""
    if not content_type or not content_type.lower().startswith("multipart/form-data") or "boundary=" not in content_type:
        raise FormError("expected multipart/form-data")
    head = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("latin-1")
    message = BytesParser(policy=HTTP).parsebytes(head + body)
    if not message.is_multipart():
        raise FormError("malformed multipart body")
    fields = {}
    for part in message.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if not name or name in fields:
            continue
        payload = part.get_payload(decode=True) or b""
        fields[name] = (part.get_filename(), part.get_content_type(), payload)
    return fields


def text_field(fields, name, limit=2000):
    """Decoded text value of a plain form field ('' when absent), capped at `limit` characters."""
    entry = fields.get(name)
    if entry is None or entry[0] is not None:
        return ""
    return entry[2].decode("utf-8", "replace")[:limit]
