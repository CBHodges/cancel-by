"""Intake checks before the Reader: 10 MiB limit, media from name + magic bytes, job IDs, input contract."""

import hashlib
from pathlib import PurePath

from .. import contracts
from ..settings import MAX_DOCUMENT_BYTES

MEDIA = {".txt": "text/plain", ".eml": "message/rfc822", ".pdf": "application/pdf", ".png": "image/png",
         ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}
MAGIC = {"application/pdf": b"%PDF-", "image/png": b"\x89PNG\r\n\x1a\n", "image/jpeg": b"\xff\xd8\xff"}


class IntakeError(ValueError):
    """Document refused before any parsing (code: too_large, empty, unsupported, media_mismatch)."""

    def __init__(self, code, detail=""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code


def check_size(data):
    """Safeguard 2: hard 10 MiB limit (and no empty documents)."""
    if not data:
        raise IntakeError("empty", "document has no bytes")
    if len(data) > MAX_DOCUMENT_BYTES:
        raise IntakeError("too_large", f"{len(data)} bytes exceeds the 10 MiB limit")


def media_for(filename, data):
    """Media type from the extension, confirmed by magic bytes (binary types) or their absence (text)."""
    media = MEDIA.get(PurePath(filename or "").suffix.lower())
    if media is None:
        raise IntakeError("unsupported", "unsupported file type")
    magic = MAGIC.get(media)
    if magic is not None and not data.startswith(magic):
        raise IntakeError("media_mismatch", "content does not match its file type")
    if magic is None and any(data.startswith(m) for m in MAGIC.values()):
        raise IntakeError("media_mismatch", "binary content disguised as text")
    return media


def sha256(data):
    """SHA-256 of exact original bytes (content identity)."""
    return hashlib.sha256(data).hexdigest()


def job_id(original_sha256, attempt):
    """Unique contract job ID for one read attempt of one document."""
    return f"JOB-{original_sha256[:16].upper()}-{attempt}"


def item_id(original_sha256):
    """Stable item ID derived from the document identity."""
    return f"ITEM-{original_sha256[:12].upper()}"


def input_message(job, original_sha256, media, data):
    """Contract-valid input metadata that accompanies the raw bytes to the Reader."""
    message = {"version": "1.0", "job": job, "original_sha256": original_sha256, "media": media,
               "byte_length": len(data)}
    return contracts.validate("input", message)
