"""T_VII rules 12.1-12.5 and 12.7 plus time-zone foundations (DATE_ONLY, DST, FIXED_OFFSET, ENGINE_TYPES)."""

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from cancelby_core.engine import calendar_math as cm
from cancelby_core.engine.outcome import EngineError, Outcome
from cancelby_core.engine.select import decide
from cancelby_core.engine.terms import EngineOptions
from cancelby_core.engine.zones import localize
from cancelby_core.evidence.semantics import parse_field
from core_support import terms

AS_OF = date(2027, 1, 1)
DAYS30 = {"value": 30, "unit": "calendar_days"}
POLICY = "exclude_anchor_include_result"


def _at(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def _cut(day, time=None, zone=None):
    return {"date": day, "time": time, "zone": zone, "operator": "on_or_before"}


def test_T_VII_DATE_ONLY_written_date_stays_explicit_without_instant():
    out = decide(terms(explicit_cutoff=_cut("2027-01-01")), AS_OF)
    assert (out.evidence, out.deadline, out.date) == ("verified", "explicit", date(2027, 1, 1))
    f = out.fields
    assert (f["precision"], f["cutoff_time"], f["utc_instant"], f["display_date"], f["cutoff_status"]) == \
        ("date_only", None, None, "2027-01-01", "unknown")


def test_T_VII_DST_FOLD_ambiguous_wall_time_unresolved_with_two_instants():
    out = decide(terms(explicit_cutoff=_cut("2027-11-07", "01:30", "America/New_York")), AS_OF)
    assert (out.evidence, out.deadline, out.error, out.date) == ("verified", "unresolved", "ambiguous_local_time", None)
    assert [_at(c) for c in out.fields["candidate_utc"]] == [_at("2027-11-07T05:30:00+00:00"),
                                                            _at("2027-11-07T06:30:00+00:00")]
    assert out.fields["no_automatic_fold_choice"] is True


def test_T_VII_DST_FOLD_python_equality_vs_utc_difference():
    ny = ZoneInfo("America/New_York")
    first, second = datetime(2027, 11, 7, 1, 30, tzinfo=ny), datetime(2027, 11, 7, 1, 30, fold=1, tzinfo=ny)
    assert first == second  # same-zone comparison ignores fold
    assert first.astimezone(timezone.utc) != second.astimezone(timezone.utc)
    assert (second.astimezone(timezone.utc) - first.astimezone(timezone.utc)).total_seconds() == 3600.0


def test_T_VII_DST_FOLD_explicit_offsets_resolve_distinct_instants():
    early = decide(terms(explicit_cutoff=_cut("2027-11-07", "01:30", "UTC-04:00")), AS_OF)
    late = decide(terms(explicit_cutoff=_cut("2027-11-07", "01:30", "UTC-05:00")), AS_OF)
    assert early.deadline == late.deadline == "explicit"
    assert _at(late.fields["utc_instant"]) - _at(early.fields["utc_instant"]) == timedelta(hours=1)


def test_T_VII_DST_GAP_nonexistent_local_time_rejected_without_shift():
    out = decide(terms(explicit_cutoff=_cut("2027-03-14", "02:30", "America/New_York")), AS_OF)
    assert (out.deadline, out.error, out.date) == ("unresolved", "nonexistent_local_time", None)
    assert out.fields["valid_unique_instants"] == [] and out.fields["no_forward_shift"] is True


@pytest.mark.parametrize("bad", [True, 1.5, -1, "30"])
def test_T_VII_ENGINE_TYPES_bad_quantities_rejected(bad):
    with pytest.raises(EngineError) as err:
        cm.check_quantity(bad)
    assert err.value.code == "invalid_input"


def test_T_VII_ENGINE_TYPES_bool_notice_gives_unresolved_no_date():
    out = decide(terms(renewal_date="2027-02-01", notice={"value": True, "unit": "calendar_days"},
                       counting_policy=POLICY), AS_OF)
    assert (out.deadline, out.error, out.date) == ("unresolved", "invalid_input", None)


def test_T_VII_ENGINE_TYPES_unsupported_unit_and_unknown_zone():
    unit = decide(terms(renewal_date="2027-02-01", notice={"value": 2, "unit": "fortnights"}), AS_OF)
    zone = decide(terms(explicit_cutoff=_cut("2027-07-01", "17:00", "Mars/Olympus")), AS_OF)
    assert (unit.deadline, unit.date) == ("unresolved", None)
    assert (zone.deadline, zone.error, zone.date) == ("unresolved", "unknown_zone", None)


def test_T_VII_ENGINE_TYPES_mixed_naive_aware_rejected():
    with pytest.raises(EngineError):
        localize(datetime(2027, 1, 1, tzinfo=timezone.utc), ZoneInfo("America/New_York"))


def test_T_VII_ENGINE_TYPES_unresolved_and_not_applicable_never_carry_dates():
    for state in ("unresolved", "not_applicable"):
        with pytest.raises(EngineError):
            Outcome(evidence="verified", deadline=state, date=date(2027, 1, 1))
    assert decide(terms(), AS_OF).decision == "not_decided"


def test_T_VII_FIXED_OFFSET_preserves_offset_without_inventing_zone():
    out = decide(terms(explicit_cutoff=parse_field(
        "explicit_cutoff", "Cancel on or before 2027-07-01T17:00:00+05:30.")), AS_OF)
    assert (out.deadline, out.date) == ("explicit", date(2027, 7, 1))
    assert out.fields["original"] == "2027-07-01T17:00:00+05:30"
    assert _at(out.fields["utc_instant"]) == _at("2027-07-01T11:30:00+00:00")
    assert out.fields["source_iana_zone"] is None


def test_T_VII_R01_EXPLICIT_source_time_and_zone_survive():
    cut = parse_field("explicit_cutoff", "Cancel on or before July 1, 2027 at 17:00 UTC.")
    out = decide(terms(explicit_cutoff=cut), AS_OF)
    assert (out.evidence, out.deadline, out.date) == ("verified", "explicit", date(2027, 7, 1))
    assert (out.fields["original_time"], out.fields["original_zone"], out.fields["boundary_operator"]) == \
        ("17:00", "UTC", "on_or_before")
    assert _at(out.fields["utc_instant"]) == _at("2027-07-01T17:00:00+00:00")


def test_T_VII_R01_INCOMPLETE_date_only_kept_missing_year_unresolved():
    date_only = decide(terms(explicit_cutoff=_cut("2027-07-01")), AS_OF)
    no_year = decide(terms(explicit_cutoff=parse_field("explicit_cutoff", "Cancel on or before July 1.")), AS_OF)
    assert (date_only.deadline, date_only.date, date_only.fields["utc_instant"]) == \
        ("explicit", date(2027, 7, 1), None)
    assert (no_year.evidence, no_year.deadline, no_year.error, no_year.date) == \
        ("partial", "unresolved", "missing_date_component", None)


def test_T_VII_R02_AMBIGUOUS_no_counting_policy_unresolved():
    out = decide(terms(renewal_date="2027-02-01", notice=DAYS30), AS_OF)
    assert (out.evidence, out.deadline, out.error, out.date) == ("verified", "unresolved", "unknown_counting", None)
    assert (out.fields["exclude_anchor_candidate"], out.fields["anchor_day_one_candidate"]) == \
        ("2027-01-02", "2027-01-03")
    assert out.fields["selected_date"] is None


def test_T_VII_R02_DAYS_explicit_policy_and_zero_notice():
    out = decide(terms(renewal_date="2027-02-01", notice=DAYS30, counting_policy=POLICY), AS_OF)
    zero = decide(terms(renewal_date="2027-02-01", notice={"value": 0, "unit": "calendar_days"},
                        counting_policy=POLICY), AS_OF)
    assert (out.deadline, out.date, out.fields["count_policy"]) == ("calculated", date(2027, 1, 2), POLICY)
    assert zero.date == date(2027, 2, 1)


def test_T_VII_R02_YEAR_crosses_into_previous_year():
    out = decide(terms(renewal_date="2027-01-15", notice=DAYS30, counting_policy=POLICY), AS_OF)
    assert (out.deadline, out.date) == ("calculated", date(2026, 12, 16))
    assert out.as_dict()["date"] == "2026-12-16"


@pytest.mark.parametrize("renewal,expected", [("2027-05-31", date(2027, 2, 28)), ("2028-05-31", date(2028, 2, 29))])
def test_T_VII_R03_MONTHS_single_operation_clamp(renewal, expected):
    out = decide(terms(renewal_date=renewal, notice={"value": 3, "unit": "calendar_months"},
                       month_end_policy="clamp_to_last_valid_day"), AS_OF)
    assert (out.deadline, out.date, out.rule_ids) == ("calculated", expected, ("12.3", "12.5"))
    assert out.fields["clamp_recorded"] is True and out.fields["months"] == 3


def test_T_VII_R03_POLICY_unknown_month_end_policy_blocks():
    out = decide(terms(renewal_date="2027-05-31", notice={"value": 3, "unit": "calendar_months"}), AS_OF)
    assert (out.evidence, out.deadline, out.error, out.date) == \
        ("verified", "unresolved", "unknown_month_end_policy", None)
    with pytest.raises(EngineError):
        cm.shift_months(date(2027, 5, 31), -1, "end_of_month")


def test_T_VII_R04_DIRECTION_exclude_and_include_anchor():
    assert cm.weekdays_before(date(2027, 3, 8), 1)[0] == date(2027, 3, 5)
    assert cm.weekdays_before(date(2027, 3, 7), 1)[0] == date(2027, 3, 5)
    assert cm.weekdays_before(date(2027, 3, 8), 1, include_anchor=True)[0] == date(2027, 3, 8)


def test_T_VII_R04_HOLIDAYS_business_days_blocked_weekday_control_counts_jan_1():
    blocked = decide(terms(renewal_date="2027-01-04", notice={"value": 5, "unit": "business_days"}), AS_OF)
    assert (blocked.evidence, blocked.deadline, blocked.error, blocked.date) == \
        ("partial", "unresolved", "unknown_business_calendar", None)
    result, counted = cm.weekdays_before(date(2027, 1, 4), 5)
    assert result == date(2026, 12, 28)
    assert [d.isoformat() for d in counted] == ["2027-01-01", "2026-12-31", "2026-12-30", "2026-12-29", "2026-12-28"]


def test_T_VII_R04_WEEKDAYS_five_weekdays_skip_weekend():
    out = decide(terms(renewal_date="2027-03-08", notice={"value": 5, "unit": "weekdays"},
                       weekday_definition="monday_to_friday_holidays_included"), AS_OF)
    assert (out.deadline, out.date, out.fields["mode"]) == ("calculated", date(2027, 3, 1), "weekday")
    assert out.fields["counted_dates"] == ["2027-03-05", "2027-03-04", "2027-03-03", "2027-03-02", "2027-03-01"]


def test_T_VII_R05_BOUNDARIES_leap_days_and_invalid_dates():
    assert cm.minus_days(date(2027, 3, 1), 1) == date(2027, 2, 28)
    assert cm.minus_days(date(2028, 3, 1), 1) == date(2028, 2, 29)
    assert cm.shift_months(date(2028, 2, 29), -12, "clamp_to_last_valid_day")[0] == date(2027, 2, 28)
    assert {y: cm.is_leap(y) for y in (1900, 2000, 2027, 2028, 2100)} == \
        {1900: False, 2000: True, 2027: False, 2028: True, 2100: False}
    with pytest.raises(EngineError) as err:
        cm.parse_date("2027-02-29")
    assert err.value.code == "invalid_input"


@pytest.mark.parametrize("anchor,expected", [(date(2027, 5, 31), date(2027, 4, 30)),
                                             (date(2027, 3, 31), date(2027, 2, 28)),
                                             (date(2027, 4, 30), date(2027, 3, 30))])
def test_T_VII_R05_MONTH_END_same_day_or_clamp(anchor, expected):
    assert cm.minus_months(anchor, 1, "same_day_or_clamp")[0] == expected


def test_T_VII_R05_RANGE_cross_year_and_overflow():
    assert cm.minus_months(date(2027, 1, 31), 2, "clamp_to_last_valid_day")[0] == date(2026, 11, 30)
    for call in (lambda: cm.minus_days(date.min, 1), lambda: cm.shift_months(date.max, 1, "clamp_to_last_valid_day")):
        with pytest.raises(EngineError) as err:
            call()
        assert err.value.code == "arithmetic_overflow"
    out = decide(terms(renewal_date="0001-01-01", notice={"value": 1, "unit": "calendar_days"},
                       counting_policy=POLICY), AS_OF)
    assert (out.deadline, out.error, out.date, out.fields["overflow_deadline"]) == \
        ("unresolved", "arithmetic_overflow", None, "unresolved")


def test_T_VII_R07_CONVERT_display_changes_source_instant_does_not():
    out = decide(terms(explicit_cutoff=_cut("2027-01-01", "01:00:00", "UTC")), AS_OF)
    assert out.date == date(2027, 1, 1)
    assert out.fields["local_time"] == "2026-12-31T20:00:00-05:00"
    assert _at(out.fields["utc_instant"]) == _at("2027-01-01T01:00:00+00:00")
    summer = decide(terms(explicit_cutoff=_cut("2027-07-01", "16:00", "UTC")), AS_OF)
    assert summer.fields["local_time"].endswith("-04:00")


def test_T_VII_UNKNOWN_ZONE_wall_time_kept_no_instant(monkeypatch):
    outs = []
    for host in ("UTC", "America/New_York"):
        monkeypatch.setenv("TZ", host)
        outs.append(decide(terms(explicit_cutoff=_cut("2027-07-01", "17:00")), AS_OF).as_dict())
    assert outs[0] == outs[1]
    assert (outs[0]["error"], outs[0]["fields"]["wall_datetime"], outs[0]["fields"]["utc_instant"]) == \
        ("unknown_zone", "2027-07-01T17:00:00", None)
    assert outs[0]["evidence"] == "partial" and outs[0]["deadline"] == "unresolved"


def test_EngineOptions_default_has_no_opt_ins():
    assert EngineOptions().opt_in_trial_fallback is False and EngineOptions().opt_in_renewal_fallback is False
