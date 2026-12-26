"""T_VII rules 12.6 and 12.8-12.12, the G5 status axes and engine property checks (T_XII_PROPERTY_*)."""

import random
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from cancelby_core.analysis.status import is_green, uncertainty_label
from cancelby_core.analysis.terms_builder import build_terms
from cancelby_core.engine import calendar_math as cm
from cancelby_core.engine.select import decide
from cancelby_core.engine.terms import EngineOptions
from cancelby_core.engine.zones import localize
from cancelby_core.evidence.semantics import parse_field
from core_support import terms

AS_OF = date(2027, 1, 1)
OPT_IN = EngineOptions(opt_in_trial_fallback=True, opt_in_renewal_fallback=True)
POLICY = "exclude_anchor_include_result"
DAYS30 = {"value": 30, "unit": "calendar_days"}


def _cut(day, time=None, zone=None):
    return {"date": day, "time": time, "zone": zone, "operator": "on_or_before"}


def test_T_VII_R06_ASSUMPTION_day_before_trial_end_with_opt_in():
    out = decide(terms(trial_end="2027-05-10", trial_conversion=True), AS_OF, OPT_IN)
    assert (out.evidence, out.deadline, out.date) == ("verified", "assumption", date(2027, 5, 9))
    assert (out.fields["rule"], out.fields["opt_in"], out.fields["cutoff_time"],
            out.fields["contractual_cutoff_verified"]) == ("12.6", True, None, False)
    assert out.label == "Assumption — verify trial terms"


@pytest.mark.parametrize("facts,options,error", [
    ({"trial_end": "2027-05-10", "trial_conversion": True}, EngineOptions(), "fallback_not_enabled"),
    ({"trial_conversion": True}, OPT_IN, "missing_trial_end"),
    ({"trial_end": "2027-05-10"}, OPT_IN, "conversion_not_established"),
    ({"trial_end": "2027-05-10", "trial_conversion": True,
      "explicit_cutoff": [_cut("2027-05-08"), _cut("2027-05-07")]}, OPT_IN, "conflicting_terms"),
])
def test_T_VII_R06_BLOCK_missing_preconditions_block_fallback(facts, options, error):
    out = decide(terms(**facts), AS_OF, options)
    assert (out.deadline, out.error, out.date) == ("unresolved", error, None)


def test_T_VII_R06_OVERRIDE_explicit_trial_cutoff_wins():
    out = decide(terms(trial_end="2027-05-10", trial_conversion=True,
                       explicit_cutoff=_cut("2027-05-08", "17:00:00", "UTC+00:00")), AS_OF, OPT_IN)
    assert (out.deadline, out.date) == ("explicit", date(2027, 5, 8))
    assert (out.fields["selected_rule"], out.fields["fallback_executed"]) == ("12.1", False)
    assert out.fields["utc_instant"] == "2027-05-08T17:00:00Z"


def test_T_VII_R08_ANCHOR_occurrences_from_original_anchor():
    monthly = cm.occurrences(date(2027, 1, 31), "month", 4)
    assert [d.isoformat() for d in monthly] == ["2027-01-31", "2027-02-28", "2027-03-31", "2027-04-30"]
    iterative, cursor = [date(2027, 1, 31)], date(2027, 1, 31)
    for _ in range(3):
        cursor = cm.shift_months(cursor, 1, "clamp_to_last_valid_day")[0]
        iterative.append(cursor)
    assert [d.isoformat() for d in iterative] == ["2027-01-31", "2027-02-28", "2027-03-28", "2027-04-28"]
    assert monthly != iterative
    annual = cm.occurrences(date(2028, 2, 29), "year", 5)
    assert [d.isoformat() for d in annual] == ["2028-02-29", "2029-02-28", "2030-02-28", "2031-02-28", "2032-02-29"]


def test_T_VII_R08_ROLL_first_nonpast_event_is_not_a_deadline():
    facts = terms(renewal_anchor="2027-01-31", cadence={"unit": "month", "day": 31},
                  month_end_policy="clamp_to_last_valid_day")
    out = decide(facts, date(2027, 3, 1))
    assert (out.deadline, out.date) == ("unresolved", None)
    assert (out.fields["projected_renewal_date"], out.fields["original_anchor"], out.fields["event_kind"]) == \
        ("2027-03-31", "2027-01-31", "projected_renewal")
    assert out.fields["historical_occurrences"] == ["2027-01-31", "2027-02-28"]
    same_day = decide(facts, date(2027, 3, 31))
    assert same_day.fields["projected_renewal_date"] == "2027-03-31"


def test_T_VII_R08_UNKNOWN_no_cadence_no_projection():
    out = decide(terms(renewal_anchor="2026-01-31"), date(2026, 12, 26))
    assert (out.evidence, out.deadline, out.error) == ("partial", "unresolved", "unknown_cadence")
    assert (out.fields["historic_renewal"], out.fields["next_renewal"]) == ("2026-01-31", None)


def test_T_VII_R09_NONRENEW_not_applicable_keeps_expiration():
    out = decide(terms(auto_renewal=False, expiration="2027-07-01"), AS_OF)
    assert (out.evidence, out.deadline, out.date, out.decision) == ("verified", "not_applicable", None, "not_decided")
    assert (out.fields["expiration"], out.fields["auto_renewal"], out.fields["cancellation_completed"]) == \
        ("2027-07-01", False, False)
    assert out.label == "Does not auto-renew; cancellation-for-renewal deadline not applicable."


def test_T_VII_R10_ASSUMPTION_day_before_renewal_with_opt_in():
    out = decide(terms(auto_renewal=True, renewal_date="2027-07-01", notice_absent=True), AS_OF, OPT_IN)
    assert (out.evidence, out.deadline, out.date) == ("partial", "assumption", date(2027, 6, 30))
    assert (out.fields["notice_period"], out.fields["opt_in"], out.fields["evidence_promoted_to_verified"]) == \
        (None, True, False)
    assert out.label == "Planning fallback — notice period unknown; verify terms."


@pytest.mark.parametrize("facts,options,error", [
    ({"auto_renewal": True, "renewal_date": "2027-07-01", "notice_absent": True}, EngineOptions(),
     "fallback_not_enabled"),
    ({"renewal_date": "2027-07-01", "notice_absent": True}, OPT_IN, "auto_renewal_unknown"),
    ({"auto_renewal": True, "notice_absent": True}, OPT_IN, "missing_renewal_date"),
    ({"auto_renewal": True, "renewal_date": "2027-07-01", "notice": [DAYS30, {"value": 45, "unit": "calendar_days"}]},
     OPT_IN, "conflicting_terms"),
])
def test_T_VII_R10_BLOCK_no_automatic_day_before(facts, options, error):
    out = decide(terms(**facts), AS_OF, options)
    assert (out.deadline, out.error, out.date) == ("unresolved", error, None)


def test_T_VII_R10_BLOCK_unreadable_and_zero_notice_are_not_absence():
    facts = {"auto_renewal": True, "renewal_date": "2027-07-01", "notice_absent": True}
    unreadable = decide(terms(**facts), AS_OF, EngineOptions(opt_in_renewal_fallback=True, evidence_unreadable=True))
    assert unreadable.error == "unreadable_evidence"
    zero = decide(terms(auto_renewal=True, renewal_date="2027-07-01", notice={"value": 0, "unit": "calendar_days"},
                        counting_policy=POLICY), AS_OF, OPT_IN)
    assert (zero.deadline, zero.date, zero.rule_ids) == ("calculated", date(2027, 7, 1), ("12.2",))


@pytest.mark.parametrize("field,values", [("renewal_date", ["2027-09-30", "2027-10-31"]),
                                          ("notice", [DAYS30, {"value": 45, "unit": "calendar_days"}])])
def test_T_VII_R11_CONFLICT_candidates_preserved_no_selection(field, values):
    base = {"renewal_date": "2027-09-30", "notice": DAYS30, "counting_policy": POLICY, field: values}
    out = decide(terms(**base), AS_OF)
    assert (out.evidence, out.deadline, out.error, out.date) == ("conflicting", "unresolved", "conflicting_terms", None)
    assert [c["value"] for c in out.fields["candidates"]] == values
    assert out.fields["selected_date"] is None and out.fields["candidate_sources_preserved"] is True


def test_T_VII_R11_MISSING_anchors_never_inferred():
    invoice_claims = [{"field": "invoice_date", "value": "2027-01-20", "status": "verified"}]
    missing = decide(build_terms([("doc", invoice_claims)]), AS_OF, OPT_IN)
    trial = decide(terms(trial_conversion=True), AS_OF, OPT_IN)
    assert (missing.evidence, missing.deadline, missing.error) == ("missing", "unresolved", "missing_renewal_date")
    assert missing.fields["no_inferred_anchor"] is True
    assert (trial.error, trial.date) == ("missing_trial_end", None)


def test_T_VII_R01_REJECT_rejected_claims_never_reach_the_engine():
    rejected = [{"field": "explicit_cutoff", "value": {"date": "2099-12-31"}, "status": "rejected"},
                {"field": "renewal_date", "value": "2027-01-20", "status": "rejected"}]
    out = decide(build_terms([("doc", rejected)]), AS_OF, OPT_IN)
    assert (out.deadline, out.date) == ("unresolved", None)


def test_T_VII_R12_AMENDMENT_supported_supersession_governs_only_its_field():
    amendment = parse_field("amendment", "This signed amendment replaces only the cancellation deadline for "
                                         "SUMMIT-WALK-01 with 2027-06-15.")
    base = {"renewal_date": "2027-07-01", "notice": DAYS30, "counting_policy": POLICY}
    out = decide(terms(**base, amendment=amendment), AS_OF)
    assert (out.evidence, out.deadline, out.date) == ("verified", "explicit", date(2027, 6, 15))
    assert out.fields["unaffected_base_terms_retained"] and out.fields["history_preserved"]
    assert out.fields["renewal_date"] == "2027-07-01" and out.fields["computed_alternative"] == "2027-06-01"
    unsupported = decide(terms(**base, explicit_cutoff=_cut("2027-06-15")), AS_OF)
    assert (unsupported.deadline, unsupported.date) == ("unresolved", None)


def test_T_VII_R12_CONFLICT_order_and_timestamps_do_not_pick_a_winner():
    contract, email = _cut("2027-06-10"), _cut("2027-06-20")
    forward = decide(terms(explicit_cutoff=[contract, email]), AS_OF)
    reverse = decide(terms(explicit_cutoff=[email, contract]), AS_OF)
    for out in (forward, reverse):
        assert (out.evidence, out.deadline, out.date, out.fields["selected_date"]) == \
            ("conflicting", "unresolved", None, None)
        assert out.fields["no_document_type_priority"] and out.fields["no_timestamp_priority"]
    assert sorted(c["value"]["date"] for c in forward.fields["candidates"]) == \
        sorted(c["value"]["date"] for c in reverse.fields["candidates"])


def test_T_VII_R12_EXPLICIT_governing_cutoff_displaces_computed_alternative():
    out = decide(terms(explicit_cutoff=_cut("2027-06-10"), governing_explicit=True, renewal_date="2027-07-01",
                       notice=DAYS30, counting_policy=POLICY), AS_OF)
    assert (out.deadline, out.date) == ("explicit", date(2027, 6, 10))
    assert out.fields["computed_alternative"] == "2027-06-01" and out.fields["displaced_candidate_preserved"]


def test_T_VII_G5_STATUS_keep_never_promotes_assumption_or_conflict():
    assumption = decide(terms(auto_renewal=True, renewal_date="2027-07-01", notice_absent=True), AS_OF,
                        OPT_IN).as_dict()
    conflict = decide(terms(renewal_date=["2027-07-01", "2027-08-01"]), AS_OF).as_dict()
    assert is_green(assumption, "keep") is False and is_green(conflict, "keep") is False
    assert (assumption["deadline"], assumption["evidence"]) == ("assumption", "partial")
    assert uncertainty_label(assumption) == "Planning fallback — notice period unknown; verify terms."


def test_T_XII_PROPERTY_ARITHMETIC_day_subtraction_inverts():
    rng = random.Random(20270101)
    for _ in range(300):
        anchor = date(2000, 1, 1) + timedelta(days=rng.randrange(0, 20000))
        n = rng.randrange(0, 400)
        assert cm.minus_days(anchor, n) + timedelta(days=n) == anchor


def test_T_XII_PROPERTY_ARITHMETIC_month_clamp_never_exceeds_anchor_day():
    rng = random.Random(7)
    for _ in range(300):
        anchor = date(2001, 1, 1) + timedelta(days=rng.randrange(0, 9000))
        result, clamped = cm.minus_months(anchor, rng.randrange(0, 40), "clamp_to_last_valid_day")
        assert result.day <= anchor.day and clamped == (result.day < anchor.day)


def test_T_XII_PROPERTY_DETERMINISM_same_terms_same_outcome():
    facts = dict(renewal_date="2027-02-15", notice=DAYS30, counting_policy=POLICY)
    assert decide(terms(**facts), AS_OF).as_dict() == decide(terms(**facts), AS_OF).as_dict()


def test_T_XII_PROPERTY_TIMEZONES_ny_eight_am_round_trip_all_year():
    ny = ZoneInfo("America/New_York")
    day = date(2027, 1, 1)
    while day.year == 2027:
        aware = localize(datetime(day.year, day.month, day.day, 8, 0), ny)
        assert aware.astimezone(ny).hour == 8
        day += timedelta(days=1)
