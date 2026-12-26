"""Opt-in planning fallbacks: Rule 12.6 (day before trial end) and Rule 12.10 (day before renewal)."""

from datetime import timedelta

from .calendar_math import parse_date
from .outcome import resolved, unresolved

TRIAL_LABEL = "Assumption — verify trial terms"
RENEWAL_LABEL = "Planning fallback — notice period unknown; verify terms."


def _absence_evidence(terms):
    return "partial" if terms.has("notice_absent") else "verified"


def trial_fallback(terms, options):
    """Rule 12.6: only with opt-in, a verified trial end and verified paid conversion."""
    if not terms.has("trial_end"):
        return unresolved("missing_trial_end", ("12.6", "12.11"), "Trial end is missing; nothing is assumed.")
    if not terms.has("trial_conversion"):
        return unresolved("conversion_not_established", ("12.6",), "Paid conversion is not established.")
    if not options.opt_in_trial_fallback:
        return unresolved("fallback_not_enabled", ("12.6",), "Rule 6 is opt-in; no assumption without it.",
                          default_opt_in=False, no_assumption_without_opt_in=True)
    trial_end = parse_date(terms.one("trial_end"))
    when = trial_end - timedelta(days=1)
    return resolved("assumption", when, ("12.6",),
                    f"Opted-in Rule 6 planning fallback: {trial_end.isoformat()} minus one day = "
                    f"{when.isoformat()}. Not a proven contractual deadline.",
                    evidence=_absence_evidence(terms), label=TRIAL_LABEL, rule="12.6", opt_in=True,
                    cutoff_time=None, contractual_cutoff_verified=False, trial_end_date=trial_end.isoformat(),
                    auto_conversion=True, notice_value=None)


def renewal_fallback(terms, renewal, options):
    """Rule 12.10: day before a verified auto-renewal when notice is documented absent and opted in."""
    if options.evidence_unreadable:
        return unresolved("unreadable_evidence", ("12.10",), "Unreadable evidence is not notice absence.")
    if terms.one("auto_renewal") is not True:
        return unresolved("auto_renewal_unknown", ("12.10",), "Auto-renewal is not established.")
    if not terms.has("notice_absent"):
        return unresolved("missing_notice", ("12.10",), "Notice period was not found; nothing is assumed.")
    if not options.opt_in_renewal_fallback:
        return unresolved("fallback_not_enabled", ("12.10",), "Rule 10 is opt-in.",
                          default_opt_in=False, no_automatic_day_before=True)
    when = renewal - timedelta(days=1)
    return resolved("assumption", when, ("12.10",),
                    f"Opted-in Rule 10 planning date: {renewal.isoformat()} minus one day = {when.isoformat()}; "
                    "not proof of contractual notice sufficiency.",
                    evidence="partial", label=RENEWAL_LABEL, notice_period=None, notice_value=None,
                    notice_unit=None, opt_in=True, rule="12.10", cutoff_time=None,
                    evidence_promoted_to_verified=False)
