"""Spend rollups and sort orders: annual spend tracked, renewing-soon dollars at risk, decisions and currencies."""

from datetime import date, timedelta

import pytest

from cancelby_core.pricing import extract, rollup, summary


def _row(item, price=None, days=None, decision="not_decided", key=None):
    cost = summary.summarize(extract.candidates(price or "", f"{item}.txt"))
    due = (date(2027, 1, 1) + timedelta(days=days)).isoformat() if days is not None else None
    return {"item": item, "cost": cost, "cost_key": key or item, "days_remaining": days, "date": due,
            "decision": decision}


@pytest.fixture
def rows():
    return rollup.mark_counted([
        _row("A", "Subscription price: $240 per month.", days=5),
        _row("B", "Subscription price: $1,200 per year.", days=20, decision="keep"),
        _row("C", "Subscription price: $450 per quarter.", days=29, decision="plan_to_cancel"),
        _row("D", "Subscription price: $19.99 per month.", days=None),
        _row("E", "One-time fee: $5,000.", days=3),
        _row("F", "Subscription price: $99.", days=2),
        _row("G", None, days=1),
        _row("H", "Subscription price: $10 per month.", days=-2)])


def test_total_annual_spend_excludes_plan_to_cancel_and_one_time(rows):
    s = rollup.summarize(rows)
    assert s["annual"] == 288000 + 120000 + 23988 + 12000 and s["count"] == 4
    assert s["annual_text"] == "$4,439.88/yr" and s["annual_monthly_text"] == "$369.99/mo"
    assert (s["cancel"], s["cancel_count"], s["cancel_text"]) == (180000, 1, "$1,800/yr")
    assert (s["one_time"], s["one_time_count"], s["one_time_text"]) == (500000, 1, "$5,000")
    assert s["unpriced"] == 2 and s["currency"] == "USD" and s["others"] == []


def test_renewing_soon_counts_only_undecided_upcoming_within_window(rows):
    s = rollup.summarize(rows)
    assert (s["soon"], s["soon_count"]) == (288000, 1)  # keep, cancel, past, undated and one-time are out
    assert s["soon_text"] == "$2,880/yr" and s["soon_monthly_text"] == "$240/mo" and s["window_days"] == 30


def test_decisions_change_totals(rows):
    rows[0]["decision"] = "keep"
    rows[2]["decision"] = "not_decided"
    s = rollup.summarize(rows)
    assert (s["soon"], s["soon_count"]) == (180000, 1)
    assert s["annual"] == 288000 + 120000 + 180000 + 23988 + 12000 and s["cancel"] == 0


def test_window_boundaries():
    inside = rollup.mark_counted([_row("A", "Subscription price: $10 per month.", days=30)])
    outside = rollup.mark_counted([_row("A", "Subscription price: $10 per month.", days=31)])
    today = rollup.mark_counted([_row("A", "Subscription price: $10 per month.", days=0)])
    assert rollup.summarize(inside)["soon_count"] == 1 and rollup.summarize(today)["soon_count"] == 1
    assert rollup.summarize(outside)["soon_count"] == 0
    assert rollup.is_soon({"days_remaining": True}) is False


def test_same_subscription_counted_once():
    rows = rollup.mark_counted([_row("A", "Subscription price: $10 per month.", key="SUB-1"),
                                _row("B", "Subscription price: $10 per month.", key="SUB-1")])
    assert [r["cost_counted"] for r in rows] == [True, False]
    assert rollup.summarize(rows)["annual"] == 12000
    split = rollup.mark_counted([_row("A", "Subscription price: $10 per month.", key="SUB-1"),
                                 _row("B", "Subscription price: $11 per month.", key="SUB-1")])
    assert [r["cost_counted"] for r in split] == [False, False] and rollup.summarize(split)["annual"] == 0


def test_currencies_are_reported_separately_never_converted():
    rows = rollup.mark_counted([_row("A", "Subscription price: $10 per month."),
                                _row("B", "Subscription price: €20 per month.")])
    s = rollup.summarize(rows)
    assert s["currency"] == "USD" and s["annual"] == 12000
    assert s["others"][0]["currency"] == "EUR" and s["others"][0]["annual_text"] == "€240/yr"
    only_eur = rollup.summarize(rollup.mark_counted([_row("B", "Subscription price: €20 per month.")]))
    assert only_eur["currency"] == "EUR" and only_eur["annual_text"] == "€240/yr"


def test_empty_and_unpriced_lists():
    s = rollup.summarize([])
    assert s["annual_text"] == "$0/yr" and s["soon_text"] == "$0/yr" and s["unpriced"] == 0
    s = rollup.summarize(rollup.mark_counted([_row("G")]))
    assert s["count"] == 0 and s["unpriced"] == 1


def test_sort_by_highest_cost_puts_unpriced_last(rows):
    ordered = [r["item"] for r in rollup.sort_rows(rows, "cost")]
    assert ordered == ["A", "C", "B", "D", "H", "E", "F", "G"]
    assert [r["order"] for r in rollup.sort_rows(rows, "cost")] == list(range(8))


def test_sort_by_soonest_deadline_puts_undated_last(rows):
    ordered = [r["item"] for r in rollup.sort_rows(rows, "deadline")]
    assert ordered == ["H", "G", "F", "E", "A", "B", "C", "D"]


def test_sort_by_cost_ranks_other_currency_after_primary_and_one_time_after_recurring():
    rows = rollup.mark_counted([_row("eur", "Subscription price: €999 per month."),
                                _row("once", "One-time fee: $99,999."),
                                _row("usd", "Subscription price: $1 per month."), _row("none")])
    assert [r["item"] for r in rollup.sort_rows(rows, "cost")] == ["usd", "eur", "once", "none"]
