"""Rules 12.8 (renewal events from the original anchor) and 12.9 (non-renewing contracts)."""

from .calendar_math import first_nonpast, parse_date
from .outcome import EngineError, Outcome, unresolved

NONRENEW_LABEL = "Does not auto-renew; cancellation-for-renewal deadline not applicable."


def renewal_event(terms, as_of):
    """Return (renewal date, rule ids, fields) or an unresolved Outcome when no event is established."""
    dates = terms.distinct("renewal_date")
    if len(dates) == 1:
        return parse_date(dates[0]), (), {"renewal_date": dates[0]}
    anchor = terms.one("renewal_anchor")
    if anchor is None:
        return unresolved("missing_renewal_date", ("12.11",),
                          "Required renewal anchor is missing; unrelated dates never fill it.",
                          no_inferred_anchor=True)
    cadence = terms.one("cadence")
    if not cadence or cadence.get("unit") not in ("month", "year"):
        return unresolved("unknown_cadence", ("12.8",),
                          "Past date remains history; unknown cadence prevents projection.",
                          historic_renewal=anchor, next_renewal=None)
    policy = terms.one("month_end_policy") or "clamp_to_last_valid_day"
    try:
        when, history = first_nonpast(parse_date(anchor), cadence["unit"], as_of, policy)
    except EngineError as exc:
        return unresolved(exc.code, ("12.8",), str(exc))
    fields = {"renewal_anchor": anchor, "original_anchor": anchor, "original_anchor_preserved": True,
              "anchor_day": parse_date(anchor).day, "historical_occurrences": [d.isoformat() for d in history],
              "event_kind": "projected_renewal", "projected_renewal_date": when.isoformat(),
              "renewal_date": when.isoformat(), "same_day_is_not_past": True}
    return when, ("12.8",), fields


def nonrenewal(terms):
    """Rule 12.9: a verified non-auto-renewing contract has no cancellation-for-renewal deadline."""
    expiration = terms.one("expiration")
    return Outcome(evidence="verified", deadline="not_applicable", rule_ids=("12.9",),
                   fields={"auto_renewal": False, "contract_end_date": expiration, "expiration": expiration,
                           "cancellation_completed": False},
                   explanation=f"Rule 9: expiration remains {expiration}; no cancellation-to-prevent-renewal "
                               "deadline exists.", label=NONRENEW_LABEL)
