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


def _key(item):
    return (item.get("field"), json.dumps(item.get("value"), sort_keys=True), item.get("quote"))


def _rank(claim):
    """Preference among duplicates: verified first, then earliest proven position, then error code."""
    start = claim.get("start")
    return (claim["status"] != "verified", start is None, start or 0, claim.get("error") or "")


def _merge(pairs):
    """Merge exact duplicates by candidate (field, value, quote), independent of candidate order."""
    merged, order = {}, []
    for key, claim in pairs:
        if key not in merged:
            order.append(key)
            merged[key] = claim
        elif _rank(claim) < _rank(merged[key]):
            merged[key] = claim
    return [merged[key] for key in order]


def verify_all(text, spans, artifact_sha256, candidates):
    """Verify every distinct (field, value, quote, occurrence, source) candidate, then merge true duplicates."""
    regions = hostile_regions(text)
    pairs, seen = [], set()
    for candidate in candidates:
        key = _key(candidate)
        full = (*key, json.dumps([candidate.get("occurrence"), candidate.get("source_sha256")], default=str))
        if full in seen:
            continue
        seen.add(full)
        pairs.append((key, verify_one(text, spans, artifact_sha256, candidate, regions)))
    return _merge(pairs)
