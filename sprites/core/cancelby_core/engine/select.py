"""Rule selection: apply the twelve rules in precedence order to verified terms for one as_of date."""

from . import rule_explicit
from .outcome import EngineError, Outcome, unresolved
from .rule_authority import conflict, find_conflict, governing_cutoff
from .rule_events import nonrenewal, renewal_event
from .rule_fallbacks import renewal_fallback, trial_fallback
from .rule_notice import notice_rule
from .terms import EngineOptions


def decide(terms, as_of, options=None):
    """Return one Outcome; typed engine errors become unresolved outcomes with no date."""
    options = options or EngineOptions()
    try:
        return _decide(terms, as_of, options)
    except EngineError as exc:
        extra = {"overflow_deadline": "unresolved"} if exc.code == "arithmetic_overflow" else {}
        return unresolved(exc.code, (), str(exc), **extra)


def _decide(terms, as_of, options):
    name = find_conflict(terms)
    if name:
        return conflict(name, terms)
    if terms.has("explicit_cutoff") or terms.has("amendment"):
        return _explicit_path(terms, as_of, options)
    if terms.one("auto_renewal") is False and terms.has("expiration"):
        return nonrenewal(terms)
    if terms.has("trial_end") or terms.has("trial_conversion"):
        return trial_fallback(terms, options)
    if not (terms.has("renewal_date") or terms.has("renewal_anchor")):
        documented = terms.has("no_renewal_terms") or terms.has("notice_absent")
        return unresolved("missing_renewal_date", ("12.11",),
                          "Required anchors remain missing; unrelated invoice or marketing dates never fill them.",
                          evidence="partial" if documented else "missing", no_inferred_anchor=True)
    return _notice_path(terms, as_of, options)


def _notice_path(terms, as_of, options):
    event = renewal_event(terms, as_of)
    if isinstance(event, Outcome):
        return event
    renewal, event_rules, event_fields = event
    notice = terms.one("notice")
    if notice is not None:
        outcome = notice_rule(renewal, notice, terms, options.include_anchor, options.business_calendar)
    else:
        outcome = renewal_fallback(terms, renewal, options)
    outcome.rule_ids = tuple(dict.fromkeys(event_rules + outcome.rule_ids))
    outcome.fields = {**event_fields, **outcome.fields}
    return outcome


def _alternative(terms, as_of, options):
    """Computed notice-based alternative for the same event, if one exists."""
    if not terms.has("notice") or not (terms.has("renewal_date") or terms.has("renewal_anchor")):
        return None
    alt = _notice_path(terms, as_of, options)
    return alt if alt.date is not None else None


def _explicit_path(terms, as_of, options):
    cut, reason = governing_cutoff(terms)
    if cut is None:
        return reason
    cut = {**cut, "inclusive": True if terms.has("cutoff_inclusive") else None}
    outcome = rule_explicit.evaluate(cut)
    alt = _alternative(terms, as_of, options)
    if reason == "amendment":
        outcome.rule_ids = tuple(dict.fromkeys(outcome.rule_ids + ("12.12",)))
        outcome.fields.update(unaffected_base_terms_retained=True, history_preserved=True,
                              amended_by=terms.sources("amendment"),
                              superseded_cutoffs=terms.distinct("explicit_cutoff"))
    elif alt is not None and outcome.date is not None and not terms.has("governing_explicit"):
        if alt.date != outcome.date:
            terms_copy = {"explicit": cut["date"], "computed": alt.date.isoformat()}
            out = conflict("explicit_cutoff", terms, "Explicit cutoff and computed notice date disagree with "
                                                     "no established applicability; explicitness alone does "
                                                     "not resolve the conflict.")
            out.fields["candidates"] = [terms_copy]
            return out
    if alt is not None:
        outcome.fields.update(computed_alternative=alt.date.isoformat(), displaced_candidate_preserved=True)
    if terms.has("trial_end"):
        outcome.fields.update(selected_rule="12.1", fallback_executed=False)
    if terms.has("renewal_date"):
        outcome.fields.setdefault("renewal_date", terms.one("renewal_date"))
    return outcome
