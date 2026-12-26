"""Reader entry point: validate the request, dispatch by media type, return a contract envelope."""

from pathlib import Path

from . import email_text, image_reader, pdf_reader, request as request_check, text_plain
from .envelope import failure_envelope, sha256_hex, success_envelope
from .errors import ReaderFailure


def _extract(media, content, ocr_enabled, workdir):
    if media == "text/plain":
        return text_plain.extract(content)
    if media == "message/rfc822":
        return email_text.extract(content)
    if media == "application/pdf":
        return pdf_reader.extract(content, ocr_enabled, workdir)
    return image_reader.extract(content, media, ocr_enabled, workdir)


def read_document(request, content, *, ocr_enabled, workdir):
    """Return {"result": reader-or-failure contract, "diagnostics": {...}} for one raw document."""
    data = bytes(content) if isinstance(content, (bytes, bytearray)) else b""
    job = request_check.safe_job(request)
    original = sha256_hex(data)
    try:
        media = request_check.validate(request, content)
        extraction = _extract(media, data, bool(ocr_enabled), Path(workdir))
    except ReaderFailure as failure:
        return failure_envelope(job, original, failure.reason, ocr_invocations=failure.ocr_invocations,
                                flags=failure.flags)
    return success_envelope(job, original, extraction, flags=extraction.flags)
