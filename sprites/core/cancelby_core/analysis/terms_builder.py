"""Turn verified claims into engine Terms (provenance kept) and document metadata; rejected claims never count."""

from ..engine.terms import TERM_FIELDS, Terms

META_FIELDS = ("company", "document_type", "subscription_id", "invoice_id", "invoice_date")
CUTOFF_KEYS = ("date", "time", "zone", "operator")


def _term_value(field, value):
    if field == "explicit_cutoff":
        return {key: value.get(key) for key in CUTOFF_KEYS}
    return value


def add_claims(terms, claims, document_ref):
    """Add a document's VERIFIED claims to terms; returns the same Terms for chaining."""
    for index, claim in enumerate(claims):
        if claim.get("status") != "verified" or claim["field"] not in TERM_FIELDS:
            continue
        terms.add(claim["field"], _term_value(claim["field"], claim["value"]), f"{document_ref}#c{index}")
    return terms


def build_terms(documents):
    """Terms from [(document_ref, claims), ...] (one document, or a group sharing a subscription)."""
    terms = Terms()
    for ref, claims in documents:
        add_claims(terms, claims, ref)
    return terms


def metadata(claims):
    """First verified value for each metadata field (company, type, IDs, invoice date)."""
    meta = {name: None for name in META_FIELDS}
    for claim in claims:
        if claim.get("status") == "verified" and claim["field"] in META_FIELDS and meta[claim["field"]] is None:
            meta[claim["field"]] = claim["value"]
    return meta
