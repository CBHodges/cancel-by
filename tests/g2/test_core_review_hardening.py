"""Codex review hardening: offset ranges, date-range overflow, strict ISO dates, evidence dedup, per-unit prices."""

from datetime import date

import pytest

from cancelby_core.engine import calendar_math as cm
from cancelby_core.engine.outcome import EngineError
from cancelby_core.engine.rule_notice import days_rule
from cancelby_core.engine.select import decide
from cancelby_core.engine.zones import resolve_zone
from cancelby_core.evidence.semantics import SemanticError, parse_field
from cancelby_core.evidence.verify import verify_all
from cancelby_core.pricing import extract, summary
from core_support import terms

AS_OF = date(2027, 1, 1)


def _cut(zone):
    return {"date": "2027-07-01", "time": "17:00", "zone": zone, "operator": "on_or_before"}


@pytest.mark.parametrize("zone", ["UTC+05:60", "UTC+24:00", "-24:00", "+99:99", "UTC-00:75"])
def test_M01_invalid_numeric_offsets_are_unresolved_never_normalized(zone):
    with pytest.raises(EngineError) as err:
        resolve_zone(zone)
    assert err.value.code == "unknown_zone"
    out = decide(terms(explicit_cutoff=_cut(zone)), AS_OF)
    assert (out.deadline, out.error, out.date) == ("unresolved", "unknown_zone", None)
    for zone_ok, minutes in (("UTC+23:59", 1439), ("-05:00", -300), ("+00:00", 0), ("UTC-23:59", -1439)):
        assert resolve_zone(zone_ok).utcoffset(None).total_seconds() == minutes * 60
    assert resolve_zone("Z").utcoffset(None).total_seconds() == 0


@pytest.mark.parametrize("when", ["2027-07-01T12:00+05:60", "2027-07-01T12:00 UTC+24:00",
                                  "2027-01-01T12:00 America/New_York (UTC-04:60)", "2027-07-01T12:00-24:00"])
def test_M01_invalid_written_offsets_rejected_by_semantic_gate(when):
    with pytest.raises(SemanticError) as err:
        parse_field("explicit_cutoff", f"Cancel no later than {when}.")
    assert err.value.code == "unsupported_interpretation"
    assert parse_field("explicit_cutoff", "Cancel no later than 2027-07-01T12:00+23:59.")["zone"] == "UTC+23:59"


def test_M02_weekdays_before_at_range_start_never_raises_raw_overflow():
    start = date(1, 1, 1)
    assert cm.weekdays_before(start, 0) == (start, [])
    assert cm.weekdays_before(start, 0, include_anchor=True) == (start, [])
    assert cm.weekdays_before(start, 1, include_anchor=True) == (start, [start])
    for anchor, count in ((start, 1), (date(1, 1, 3), 5)):
        with pytest.raises(EngineError) as err:
            cm.weekdays_before(anchor, count)
        assert err.value.code == "arithmetic_overflow"
    assert cm.weekdays_before(date(2027, 1, 11), 1) == (date(2027, 1, 8), [date(2027, 1, 8)])


def test_M03_alternative_counting_candidate_overflow_is_typed():
    with pytest.raises(EngineError) as err:
        days_rule(date(1, 1, 1), 2, None)
    assert err.value.code == "arithmetic_overflow"
    out = days_rule(date(2027, 2, 1), 30, None)
    assert out.fields["anchor_day_one_candidate"] == "2027-01-03"


@pytest.mark.parametrize("text", ["2027-W01-1", "2027-001", "20270101", "2027-1-01", "２０２７-01-01"])
def test_L01_parse_date_accepts_only_gregorian_yyyy_mm_dd(text):
    with pytest.raises(EngineError):
        cm.parse_date(text)
    assert cm.parse_date("2027-01-04") == date(2027, 1, 4)
    assert cm.parse_date(date(2027, 1, 4)) == date(2027, 1, 4)


def test_M04_distinct_occurrences_each_verified_independent_of_order():
    sentence = "The next renewal date is 2027-09-30."
    text = f"{sentence} Some filler text here. {sentence}"
    second = text.rindex(sentence)
    spans = [{"page": 1, "start": second, "end": len(text)}]
    base = {"field": "renewal_date", "value": "2027-09-30", "quote": sentence, "source_sha256": "a" * 64}
    first_cand, second_cand = {**base, "occurrence": 0}, {**base, "occurrence": 1}
    results = [verify_all(text, spans, "a" * 64, order) for order in
               ([first_cand, second_cand], [second_cand, first_cand])]
    for claims in results:
        assert len(claims) == 1 and claims[0]["status"] == "verified" and claims[0]["start"] == second
    assert results[0] == results[1]
    plain = verify_all(text, [{"page": 1, "start": 0, "end": len(text)}], "a" * 64,
                       [first_cand, {**base, "occurrence": 0}])
    assert len(plain) == 1 and plain[0]["status"] == "verified"


@pytest.mark.parametrize("text", [
    "Subscription fee is $20 per month per account.", "Subscription fee is $5 per workspace per month.",
    "Subscription fee is $3 per organization, billed monthly.", "Subscription fee is $0.01 per API call.",
    "Subscription fee is $9 per endpoint monthly.", "Subscription fee is $4 per mailbox per month.",
    "Subscription fee is $50 per project per year.", "Subscription fee is $2 per gigabyte monthly.",
    "Subscription fee is $10 each account monthly.", "Subscription fee is $10/account/month.",
    "Subscription fee is $10 per-seat monthly."])
def test_M05_quantity_dependent_prices_are_per_unit_and_never_totaled(text):
    (found,) = extract.candidates(text, "doc.txt")
    assert found["note"] == "per_unit"
    view = summary.summarize([found])
    assert view["status"] != "recurring" and view["annual_cents"] is None
    for plain in ("Subscription fee is $20 per month.", "Subscription fee is $20/mo.", "Fee is $99 per quarter.",
                  "Subscription fee is $20 per annum.", "Subscription price is $20 per calendar month.",
                  "Subscription fee is $20 per the agreement, billed monthly."):
        assert extract.candidates(plain, "doc.txt")[0]["note"] is None
