"""Table-of-Contents proof quotes: exact verified quotes only, and only for rows whose deadline is proven.

Rows that are unreadable, awaiting OCR confirmation, conflicting, partial (for example a missing notice
period) or resting on an assumption get no quotes, so the UI keeps its honest "Couldn't find it" or
confirmation state instead of showing text that looks like proof.
"""

from .status import ESTABLISHED

IDENTITY_FIELDS = ("company", "document_type", "subscription_id")


def has_verified_proof(result):
    """True only when evidence is verified, the deadline is established and no OCR review is pending."""
    return (result.get("evidence") == "verified" and result.get("deadline") in ESTABLISHED
            and not result.get("fields", {}).get("review_required"))


def proof_quotes(result, claims):
    """[{field, quote}] in document order: verified, non-identity, de-duplicated, text exactly as extracted."""
    if not has_verified_proof(result):
        return []
    seen, quotes = set(), []
    for claim in claims:
        quote = claim.get("quote")
        if claim.get("status") != "verified" or not quote or claim.get("field") in IDENTITY_FIELDS:
            continue
        if quote in seen:
            continue
        seen.add(quote)
        quotes.append({"field": claim.get("field"), "quote": quote})
    return quotes
