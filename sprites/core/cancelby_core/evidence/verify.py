"""Claim verification: exact quote proof + span locator + injection quarantine + semantic gate per candidate."""

import json

from .injection import hostile_regions, in_hostile_region
from .quotes import QuoteError, locate, prove
from .semantics import SemanticError, check


def _coerce(value):
    """Providers may return JSON-encoded scalars or objects as strings; decode them without guessing."""
    if isinstance(value, str) and value[:1] in ("{", "[") or value in ("true", "false"):
        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


def _rejected(candidate, code, proof=None):
    claim = {"field": candidate.get("field"), "value": candidate.get("value"), "quote": candidate.get("quote"),
             "status": "rejected", "error": code}
    if proof is not None:
        claim.update(start=proof.start, end=proof.end, utf16_start=proof.utf16_start, utf16_end=proof.utf16_end)
    return claim


def verify_one(text, spans, artifact_sha256, candidate, regions):
    """Return a verified or rejected claim dict for one candidate."""
    source = candidate.get("source_sha256")
    if source is not None and source != artifact_sha256:
        return _rejected(candidate, "wrong_document")
    try:
        proof = prove(text, candidate["quote"], candidate.get("occurrence"))
        locator = locate(spans, proof)
    except QuoteError as exc:
        return _rejected(candidate, exc.code)
    if in_hostile_region(regions, proof.start, proof.end):
        return _rejected(candidate, "injection_quarantined", proof)
    try:
        value = check(candidate["field"], _coerce(candidate["value"]), candidate["quote"])
    except SemanticError as exc:
        return _rejected(candidate, exc.code, proof)
    return {"field": candidate["field"], "value": value, "quote": candidate["quote"], "status": "verified",
            "error": None, "start": proof.start, "end": proof.end, "utf16_start": proof.utf16_start,
            "utf16_end": proof.utf16_end, "occurrence": proof.occurrence, "locator": locator}


def verify_all(text, spans, artifact_sha256, candidates):
    """Verify every candidate independently; duplicates of the same (field, value, quote) are merged."""
    regions = hostile_regions(text)
    claims, seen = [], set()
    for candidate in candidates:
        key = (candidate.get("field"), json.dumps(candidate.get("value"), sort_keys=True), candidate.get("quote"))
        if key in seen:
            continue
        seen.add(key)
        claims.append(verify_one(text, spans, artifact_sha256, candidate, regions))
    return claims
