"""Rank earliest-deadline questions and choose relevant proof quotes from live Pinecone matches."""

import re
from datetime import date

from . import pinecone_fallback

EARLIEST = re.compile(
    r"\b(?:earliest|soonest)\b.*\b(?:cancel\w*|deadline\w*|contract\w*|subscription\w*)\b"
    r"|\b(?:next|first)\b.{0,30}\b(?:cancel\w*|deadline\w*)\b", re.I)


def wants_earliest(question):
    """Whether the question asks which contract must be cancelled first."""
    return bool(EARLIEST.search(question or ""))


def search_limit(question, records, top_k):
    """Retrieve the full corpus for date ordering, within Pinecone's supported result size."""
    if wants_earliest(question):
        return max(top_k, min(len(records), 1000))
    return top_k


def _date_key(match):
    try:
        return 0, date.fromisoformat(str(match.get("cancel_by") or ""))
    except ValueError:
        return 1, date.max


def refine(question, matches, records, top_k):
    """Keep Pinecone results, select a relevant exact quote, and order earliest-deadline answers."""
    current = {str(r.get("item_id")): r for r in records if r.get("item_id")}
    wanted = pinecone_fallback.tokens(question)
    if wants_earliest(question):
        wanted.update({"cancel", "cancellation", "notice", "deadline"})
    refined = []
    for match in matches:
        view = dict(match)
        record = current.get(str(match.get("item_id")))
        if record and record.get("quotes"):
            view["quote"] = pinecone_fallback._best_quote(record, wanted)
        refined.append(view)
    if wants_earliest(question):
        refined.sort(key=_date_key)
    return refined[:top_k]
