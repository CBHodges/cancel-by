"""Local validation of extractor output: closed candidate shape, known fields and bounded sizes."""

import json

from ..evidence.semantics import FIELDS

MAX_CANDIDATES = 200
MAX_QUOTE = 1000
ALLOWED_KEYS = {"field", "value", "quote", "occurrence", "source_sha256"}


class CandidateError(ValueError):
    """The extractor response is structurally invalid and is rejected as a whole."""


def _check_value(value):
    if isinstance(value, (str, bool, int)) or value is None:
        return
    if isinstance(value, dict) and all(isinstance(k, str) for k in value):
        if len(json.dumps(value)) <= 2000:
            return
    raise CandidateError("candidate value has an unsupported type or size")


def _check_one(index, item):
    if not isinstance(item, dict):
        raise CandidateError(f"candidate {index} is not an object")
    unknown = set(item) - ALLOWED_KEYS
    if unknown or not {"field", "value", "quote"} <= set(item):
        raise CandidateError(f"candidate {index} has missing or unknown keys")
    if item["field"] not in FIELDS:
        raise CandidateError(f"candidate {index} names an unknown field")
    if not isinstance(item["quote"], str) or not 0 < len(item["quote"]) <= MAX_QUOTE:
        raise CandidateError(f"candidate {index} quote is not a bounded string")
    occurrence = item.get("occurrence")
    if occurrence is not None and (isinstance(occurrence, bool) or not isinstance(occurrence, int)):
        raise CandidateError(f"candidate {index} occurrence is not an integer")
    _check_value(item["value"])


def validate(raw):
    """Return a list of candidate dicts or raise CandidateError; nothing is repaired or guessed."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError as exc:
            raise CandidateError("extractor output is not JSON") from exc
    if isinstance(raw, dict) and set(raw) == {"candidates"}:
        raw = raw["candidates"]
    if not isinstance(raw, list):
        raise CandidateError("extractor output must be a list of candidates")
    if len(raw) > MAX_CANDIDATES:
        raise CandidateError("too many candidates")
    for index, item in enumerate(raw):
        _check_one(index, item)
    return [dict(item) for item in raw]
