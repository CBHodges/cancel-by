"""Contract cost on the pages: /demo samples and scenarios, owner dashboard, item view, decisions and backfill."""

import re
import time

import pytest

from cancelby_core.analysis import costs
from cancelby_core.pipeline import runs, state
from cancelby_core.pricing import extract, rollup
from cancelby_core.storage.db import Database
from cancelby_core.web import views
from core_support import by_source, make_agent
from g2_support import fixture_bytes
from web_support import build, login


@pytest.fixture(scope="module")
def demo_html(tmp_path_factory):
    client, _, _ = build(tmp_path_factory.mktemp("cost-demo"), sync=False)
    return client.get("/demo").text


@pytest.fixture
def owner(tmp_path):
    client, app, creds = build(tmp_path, ids=("F05", "F10", "F11", "F13"))
    return client, app, login(client, creds)


def _sample(html, key):
    return re.search(r'<li [^>]*data-sample="' + key + r'".*?</li>', html, re.S).group(0)


def _text(fragment):
    return " ".join(re.sub(r"<[^>]+>", " ", fragment).split())


def _spend(html):
    return _text(re.search(r'<div class="kpis spend-kpis".*?\n</div>', html, re.S).group(0))


def test_demo_spend_metrics_are_at_the_top_and_defined(demo_html):
    assert demo_html.index("spend-kpis") < demo_html.index('id="sample-list"') < demo_html.index('id="about-h"')
    spend = _spend(demo_html)
    assert "Total Annual Spend Tracked $12,545.88/yr $1,045.49/mo monthly equivalent · 10 contracts" in spend
    assert "Renewing Soon ($ at risk) $6,305.88/yr $525.49/mo monthly equivalent · 6 contracts" in spend
    assert "next 30 days" in spend and "no Keep or Plan to cancel decision" in spend
    assert "One-time costs (separate): $5,000 across 1" in spend and "Not in totals 3" in spend


@pytest.mark.parametrize(("key", "texts"), [
    ("F01", ("$19.99/mo", "$239.88/yr", "Subscription price: $19.99 per month.")),
    ("F02", ("$240/mo", "$2,880/yr", "Annual subscription price: $2,880.00 per year, billed annually.")),
    ("F06", ("$150/mo", "$1,800/yr", "Contract price: $450.00 per quarter, billed quarterly.")),
    ("F10", ("$5,000 one-time", "One-time cost · not recurring spend")),
    ("F11", ("$99", "Billing period not stated")),
    ("F12", ("Cost not stated",)), ("F13", ("Cost not stated",))])
def test_every_demo_row_shows_its_cost(demo_html, key, texts):
    row = _sample(demo_html, key)
    assert '<div class="cost cost-' in row
    for text in texts:
        assert text in row, (key, text)


def test_demo_rows_carry_evidence_and_sort_data(demo_html):
    assert len(re.findall(r'<div class="cost cost-', demo_html)) == 14
    f01 = _sample(demo_html, "F01")
    assert "Synthetic pricing addendum" in f01 and "F01_pricing_addendum.txt" in f01
    assert 'data-cost-rank="0" data-cost-sort="23988" data-currency="USD" data-annual-cents="23988"' in f01
    assert 'data-annual-cents=""' in _sample(demo_html, "F10") and 'data-cost-rank="3"' in _sample(demo_html, "F13")
    assert "Late payment fee" not in f01 and "Hostile" in _sample(demo_html, "F13")
    assert 'data-sort-target="sample-list"' in demo_html and 'data-sort-target="demo-toc"' in demo_html
    assert 'data-sort="cost"' in demo_html and "Highest cost" in demo_html and "Soonest deadline" in demo_html


def test_demo_scenario_results_include_costs(tmp_path):
    client, _, _ = build(tmp_path, sync=False)
    run_id = client.post("/demo/api/runs", json={"scenario": "walking_skeleton"}).json()["run_id"]
    view = client.get(f"/demo/api/runs/{run_id}").json()
    for _ in range(600):
        if view["done"]:
            break
        time.sleep(0.1)
        view = client.get(f"/demo/api/runs/{run_id}").json()
    by_company = {row["company"]: row["cost"] for row in view["items"]}
    assert by_company["Summit Harbor Demo Ltd."]["annual_text"] == "$2,400/yr"
    assert by_company["Ember Vale Demo Ltd."]["monthly_text"] == "$129/mo"
    assert {row["date"] for row in view["items"]} >= {"2027-01-16", "2027-05-31"}


def test_owner_dashboard_shows_spend_costs_and_sort(owner):
    client, _, _ = owner
    html = client.get("/").text
    assert html.index("spend-kpis") < html.index('id="owner-toc"')
    spend = _spend(html)
    assert "Total Annual Spend Tracked $1,548/yr $129/mo" in spend and "Renewing Soon ($ at risk) $1,548/yr" in spend
    assert "One-time costs (separate): $5,000" in spend
    rows = re.findall(r'<li class="toc-row has-cost.*?</li>', html, re.S)
    assert len(rows) == 4 and all('<div class="cost cost-' in r for r in rows)
    assert [re.search(r'data-order="(\d+)"', r).group(1) for r in rows] == ["0", "1", "2", "3"]
    assert sum("Cost not stated" in r for r in rows) == 1 and 'data-sort-target="owner-toc"' in html


def test_owner_api_and_item_page_show_cost_with_evidence(owner):
    client, _, _ = owner
    items = {r["company"]: r for r in client.get("/api/items").json()["items"]}
    ember = items["Ember Vale Demo Ltd."]
    assert ember["cost"]["monthly_cents"] == 12900 and ember["cost"]["annual_cents"] == 154800
    assert items["Lumen Brook Demo Ltd."]["cost"]["status"] == "not_stated"
    detail = client.get(f"/api/items/{ember['item']}").json()
    assert detail["cost"]["quotes"][0]["quote"] == "Subscription price: $129.00 per month."
    page = client.get(f"/items/{ember['item']}").text
    card = _text(re.search(r'<section class="card cost-card".*?</section>', page, re.S).group(0))
    assert "$129/mo $1,548/yr" in card and "Subscription price: $129.00 per month." in card
    assert "Synthetic pricing addendum F05_pricing_addendum.txt" in card


def test_owner_decisions_update_totals(owner):
    client, _, csrf = owner
    ember = next(r for r in client.get("/api/items").json()["items"] if r["company"] == "Ember Vale Demo Ltd.")
    url = f"/api/items/{ember['item']}/decision"
    assert client.post(url, json={"decision": "keep", "expected_version": 0}, headers=csrf).status_code == 200
    spend = _spend(client.get("/").text)
    assert "Total Annual Spend Tracked $1,548/yr" in spend and "Renewing Soon ($ at risk) $0/yr" in spend
    assert client.post(url, json={"decision": "plan_to_cancel", "expected_version": 1}, headers=csrf).status_code == 200
    spend = _spend(client.get("/").text)
    assert "Total Annual Spend Tracked $0/yr" in spend and "Plan to cancel: $1,548/yr" in spend


def test_costs_never_change_engine_records_or_revision(tmp_path):
    agent = make_agent(tmp_path, ["F05", "F10", "F13", "WS01"])
    runs.box_sync(agent)
    before = ({i["id"]: i["record_sha256"] for i in agent.items.items()}, agent.ops.revision())
    rows = views.toc(agent)
    assert all("cost" in r for r in rows)
    assert ({i["id"]: i["record_sha256"] for i in agent.items.items()}, agent.ops.revision()) == before


def test_existing_database_backfills_costs_without_reset(tmp_path):
    path = tmp_path / "core.sqlite3"
    agent = make_agent(tmp_path, ["F05", "F13"], db=Database(path))
    runs.box_sync(agent)
    agent.db.execute("DROP TABLE costs")  # a database created before costs existed
    agent.db.close()
    reopened = make_agent(tmp_path, ["F05", "F13"], db=Database(path))
    assert reopened.db.query("SELECT COUNT(*) AS n FROM costs")[0]["n"] == 0
    found = {r["company"]: r["cost"] for r in views.toc(reopened)}
    assert found["Ember Vale Demo Ltd."]["annual_text"] == "$1,548/yr"
    assert found["Lumen Brook Demo Ltd."]["headline"] == "Cost not stated"
    assert reopened.db.query("SELECT COUNT(*) AS n FROM costs")[0]["n"] == 2
    assert len(reopened.items.items()) == 2  # nothing re-ingested or reset


def test_stale_cost_records_are_re_extracted(tmp_path):
    agent = make_agent(tmp_path, ["F05"])
    runs.box_sync(agent)
    doc_id = agent.evidence.documents()[0]["id"]
    agent.costs.put(doc_id, None, "price-0:old", [])
    assert costs.ensure(agent)[doc_id][0]["quote"] == "Subscription price: $129.00 per month."
    assert agent.costs.all()[doc_id]["version"] == costs.version()


def test_scanned_price_needs_confirmation_before_it_counts(tmp_path):
    agent = make_agent(tmp_path, ocr=True)
    tl = agent.timeline()
    agent.ingest(fixture_bytes("F14"), "F14_scanned.pdf", "upload", "F14", tl)
    state.recompute(agent, tl)
    item = by_source(agent, "F14")
    artifact = agent.evidence.latest_artifact(item["document_id"])
    scanned = extract.candidates("Subscription price: $360.00 per year.", "F14_scanned.pdf")
    agent.costs.put(item["document_id"], artifact["id"], costs.version(), scanned)
    assert costs.item_cost(agent, item["id"])["status"] == "needs_confirmation"
    state.confirm_review(agent, item["id"], artifact["artifact_sha256"])
    assert costs.item_cost(agent, item["id"])["annual_text"] == "$360/yr"
    assert costs.item_cost(agent, "ITEM-UNKNOWN")["status"] == "not_stated"


def test_sample_rows_sort_by_highest_cost(demo_html):
    keys = re.findall(r'data-sample="(F\d\d)"', demo_html)
    ranks = {k: int(re.search(r'data-cost-rank="(\d)"', _sample(demo_html, k)).group(1)) for k in keys}
    assert sorted(ranks.values()).count(0) == 10 and ranks["F10"] == 2 and ranks["F13"] == 3
    rows = [{"item": k, "cost": {"sort_rank": ranks[k], "sort_cents": 0}, "date": None} for k in keys]
    assert [r["item"] for r in rollup.sort_rows(rows, "cost")][-3:] == sorted(["F11", "F12", "F13"])
