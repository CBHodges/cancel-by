"""Calendar entries: which items get a calendar event (verified, dated, not Keep) and the facts it shows.

An item qualifies only when its deadline is proven by verified quotes (the same rule that gates proof
quotes in the Table of Contents), so OCR terms awaiting confirmation, unreadable documents, conflicts,
assumptions and unresolved items never reach a calendar. A Keep decision suppresses the event
(safeguard 3: Keep suppresses reminders).
"""

from datetime import date

from ..analysis.proof import has_verified_proof, proof_quotes
from ..analysis.status import DECISION_LABELS


def eligible(result, decision):
    """True when an item should appear on the owner's calendar."""
    return decision != "keep" and has_verified_proof(result) and bool(result.get("date"))


def _claims_for(agent, item):
    artifact = agent.evidence.latest_artifact(item["document_id"])
    return agent.evidence.claims(artifact["id"]) if artifact else []


def entry_for(agent, item):
    """Calendar facts for one item row, or None when it is not eligible."""
    decision = agent.items.decision(item["id"])[0]
    result = item["result"]
    if not eligible(result, decision):
        return None
    fields = result.get("fields", {})
    return {
        "item_id": item["id"], "company": item.get("company") or "Unknown company",
        "date": date.fromisoformat(result["date"]), "renewal_date": fields.get("renewal_date"),
        "quotes": [q["quote"] for q in proof_quotes(result, _claims_for(agent, item))],
        "source": fields.get("source_name"), "decision_label": DECISION_LABELS[decision],
        "updated_at": item.get("updated_at"),
    }


def all_entries(agent):
    """Eligible calendar entries for every item, in document order."""
    found = (entry_for(agent, item) for item in agent.items.items())
    return [entry for entry in found if entry is not None]


def item_entry(agent, item_id):
    """Calendar entry for one item id, or None (unknown or not eligible)."""
    item = agent.items.item(item_id)
    return entry_for(agent, item) if item else None
