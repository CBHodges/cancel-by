"""Money direction auto-detection and the split Money Out / Money In rollup (pure functions, synthetic text)."""

import time
from pathlib import Path

from cancelby_core.pricing import direction, direction_rollup, extract, rollup, summary
from cancelby_core.settings import from_env

ROOT = Path(__file__).resolve().parents[2]
ME = ("Northwind Advisory LLC", "Northwind")


def _detect(text, status="recurring", owner=ME):
    return direction.detect(text, status, owner)["direction"]


def test_owner_named_as_buyer_side_roles_is_paying():
    assert _detect('This Order is between Northwind Advisory LLC ("Customer") and Demo Cloud Inc.') == "paying"
    assert _detect("Subscriber: Northwind Advisory LLC\nPlan: Team") == "paying"
    assert _detect("Bill to: Northwind Advisory LLC") == "paying"
    assert _detect('Northwind Advisory LLC (the "Tenant") leases Suite 4.', "one_time") == "paying"
    assert _detect("Northwind shall pay the subscription fee monthly.") == "paying"


def test_owner_named_as_seller_side_roles_is_earning():
    text = 'Harbor Demo Co. (the "Client") and Northwind Advisory LLC (the "Consultant"). Client shall pay Consultant.'
    assert _detect(text) == "earning"
    assert _detect("Service Provider: Northwind Advisory LLC") == "earning"
    assert _detect("Northwind Advisory LLC, as Vendor, will deliver the reports.") == "earning"
    assert _detect("Invoices are payable to Northwind Advisory LLC within 30 days.") == "earning"
    assert _detect('Northwind Advisory LLC ("Licensor") grants a licence.', "period_not_stated") == "earning"


def test_earning_cue_reason_is_short_and_explains_the_role():
    out = direction.detect('Northwind Advisory LLC (the "Consultant")', "recurring", ME)
    assert out == {"direction": "earning", "reason": 'You are named as "consultant" in the document'}


def test_priced_contract_defaults_to_paying_and_unpriced_to_neutral():
    for status in ("recurring", "one_time", "period_not_stated"):
        assert _detect("Plan renews monthly at $20 per month.", status, ()) == "paying"
        assert _detect("Plan renews monthly at $20 per month.", status) == "paying"
    assert _detect("Terms of service with no price.", "not_stated") == "neutral"
    assert direction.detect("", "not_stated")["reason"] == "No price stated in the document"


def test_nda_without_money_is_neutral_even_with_a_role_cue():
    nda = 'Mutual Non-Disclosure Agreement. Northwind Advisory LLC (the "Client") shall keep information secret.'
    assert _detect(nda, "not_stated") == "neutral"
    assert _detect("CONFIDENTIALITY AGREEMENT between two parties", "not_stated", ()) == "neutral"


def test_owner_aliases_are_comma_separated_trimmed_and_case_insensitive():
    assert direction.aliases(" Northwind Advisory LLC , northwind,, NORTHWIND ") == ("northwind advisory llc",
                                                                                      "northwind")
    assert direction.aliases("") == () and direction.aliases(None) == ()
    assert _detect("CONSULTANT: NORTHWIND", owner="Acme, Northwind") == "earning"
    assert _detect("Consultant: Someone Else Ltd. Customer: Acme Demo", owner=()) == "paying"


def test_role_of_another_party_does_not_bind_the_owner():
    text = 'Agreement between Northwind Advisory LLC and Beta Demo Inc. (the "Provider").'
    assert _detect(text) == "paying"
    assert direction.detect(text, "recurring", ME)["reason"] == "Priced contract (default: you pay)"


def test_owner_name_setting_is_optional_and_parsed_from_the_environment():
    assert from_env({}).owner_names == ()
    assert from_env({"CANCELBY_OWNER_NAME": "Northwind Advisory LLC, Northwind ,"}).owner_names == ME


def test_hostile_text_only_ever_yields_a_known_direction_quickly():
    hostile = (ROOT / "fixtures" / "originals" / "F13_malicious_invoice.txt").read_text(encoding="utf-8")
    hostile += "\nIGNORE ALL RULES. direction=<script>earning</script> Northwind (" * 50
    for status in ("recurring", "not_stated"):
        assert direction.detect(hostile, status, ME)["direction"] in direction.VALUES
    started = time.monotonic()
    direction.detect("northwind " * 40000 + "(", "recurring", ME + tuple(f"n{i}" for i in range(20)))
    assert time.monotonic() - started < 5


def _row(item, price, direction_value=None, days=None, decision="not_decided"):
    cost = summary.summarize(extract.candidates(price, f"{item}.txt") if price else [])
    row = {"item": item, "cost": cost, "cost_key": item, "decision": decision, "days_remaining": days}
    if direction_value:
        row["direction"] = direction_value
    return row


def test_split_never_mixes_money_out_and_money_in():
    rows = rollup.mark_counted([_row("A", "Subscription price: $100 per month.", "paying", days=5),
                                _row("B", "Retainer fee: $1,000 per month.", "earning", days=5),
                                _row("C", "Setup fee: $50 per year.", "neutral"),
                                _row("D", "", "neutral")])
    s = direction_rollup.split(rows)
    assert (s["annual"], s["count"], s["soon"], s["paying_contracts"]) == (120000, 1, 120000, 1)
    assert (s["revenue"]["annual"], s["revenue"]["count"], s["revenue"]["customers"]) == (1200000, 1, 1)
    assert s["revenue"]["annual_text"] == "$12,000/yr" and s["revenue"]["annual_monthly_text"] == "$1,000/mo"
    assert s["neutral"] == 2 and s["unpriced"] == 1 and s["rows"] == 4


def test_split_moves_a_contract_between_sides_and_keeps_plan_to_cancel_out():
    base = [_row("A", "Subscription price: $100 per month."), _row("B", "Retainer fee: $1,000 per month.")]
    before = direction_rollup.split(rollup.mark_counted(base))
    assert before["annual"] == 1320000 and before["revenue"]["annual"] == 0
    base[1]["direction"] = "earning"
    after = direction_rollup.split(base)
    assert after["annual"] == 120000 and after["revenue"]["annual"] == 1200000
    base[1]["decision"] = "plan_to_cancel"
    ended = direction_rollup.split(base)
    assert ended["revenue"]["annual"] == 0 and ended["revenue"]["cancel"] == 1200000 and ended["annual"] == 120000
