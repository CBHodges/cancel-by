"""Build contract-exact reader/failure results and the diagnostics envelope returned to core."""

import hashlib

from .limits import CONTRACT_VERSION


def sha256_hex(data):
    """Lower-case SHA-256 hex digest of bytes."""
    return hashlib.sha256(data).hexdigest()


def diagnostics(ocr_invocations=0, flags=(), engine=None, pages=0, confidence=None):
    """Diagnostics dict kept outside the frozen result contract."""
    return {"ocr_invocations": ocr_invocations, "active_content_flags": list(flags), "engine": engine,
            "pages": pages, "confidence": confidence}


def failure_envelope(job, original_sha256, reason, **diag):
    """Envelope whose result validates against contracts/failure.schema.json."""
    result = {"version": CONTRACT_VERSION, "job": job, "original_sha256": original_sha256, "reason": reason}
    return {"result": result, "diagnostics": diagnostics(**diag)}


def success_envelope(job, original_sha256, extraction, flags=()):
    """Envelope whose result validates against contracts/reader.schema.json.

    `extraction` is an Extraction (text, spans, method, engine, pages, ocr_invocations, confidence).
    """
    result = {
        "version": CONTRACT_VERSION, "job": job, "original_sha256": original_sha256,
        "artifact_sha256": sha256_hex(extraction.text.encode("utf-8")),
        "method": extraction.method, "engine": extraction.engine,
        "text": extraction.text, "spans": extraction.spans,
    }
    diag = diagnostics(extraction.ocr_invocations, flags, extraction.engine, extraction.pages,
                       extraction.confidence)
    return {"result": result, "diagnostics": diag}
