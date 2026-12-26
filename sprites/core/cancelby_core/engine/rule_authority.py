"""Rules 12.11 (missing/conflicting inputs) and 12.12 (authority, supersession and amendments)."""

from .outcome import unresolved

CONFLICT_FIELDS = ("renewal_date", "notice", "auto_renewal", "trial_end", "renewal_anchor", "cadence")


def conflict(field_name, terms, explanation=None):
    """Unresolved conflict that preserves every candidate and its source; no date is selected."""
    candidates = [{"value": fact.value, "source": fact.source} for fact in terms.all(field_name)]
    return unresolved(
        "conflicting_terms", ("12.11", "12.12"),
        explanation or "Conflicts block selected calculations rather than choosing earliest or latest; "
                       "no contract-over-email, timestamp or document-type priority is applied.",
        evidence="conflicting", conflicting_field=field_name, candidates=candidates, selected_date=None,
        candidate_sources_preserved=True, no_document_type_priority=True, no_timestamp_priority=True,
        no_earliest_candidate_as_authority=True)


def find_conflict(terms):
    """First term field with more than one distinct verified value, or None."""
    for name in CONFLICT_FIELDS:
        if len(terms.distinct(name)) > 1:
            return name
    return None


def amendment_cutoff(terms):
    """Explicit cutoff established by a supported term-specific amendment, else None."""
    for amendment in terms.distinct("amendment"):
        if amendment.get("replaces") == "cancellation_deadline" and amendment.get("date"):
            return {"date": amendment["date"], "time": None, "zone": None, "operator": "on_or_before"}
    return None


def governing_cutoff(terms):
    """Return (cutoff, reason) for the cutoff that governs, or (None, conflict outcome) when unresolved."""
    amended = amendment_cutoff(terms)
    if amended is not None:
        return amended, "amendment"
    cutoffs = terms.distinct("explicit_cutoff")
    if len(cutoffs) > 1:
        return None, conflict("explicit_cutoff", terms,
                              "Inconsistent explicit cutoffs without a supported supersession relationship.")
    return cutoffs[0], "explicit"
