"""Public /demo proof quotes: exact verified quotes on proven rows only, rendered without HTML sinks."""

import re
import time
from pathlib import Path

import pytest

from cancelby_core.analysis.proof import proof_quotes
from cancelby_core.pipeline import state
from web_support import build

STATIC = Path(__file__).resolve().parents[2] / "sprites" / "core" / "cancelby_core" / "web" / "static"
HTML_SINKS = re.compile(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|createContextualFragment"
                        r"|srcdoc|DOMParser|\beval\(|new Function")


@pytest.fixture
def web(tmp_path):
    return build(tmp_path, sync=False)


def _finish(client, scenario):
    run_id = client.post("/demo/api/runs", json={"scenario": scenario}).json()["run_id"]
    for _ in range(600):
        view = client.get(f"/demo/api/runs/{run_id}").json()
        if view["done"]:
            return view
        time.sleep(0.05)
    raise AssertionError("demo run did not finish")


def _texts(app, run_id):
    agent = app.state.demo.runs[run_id]["agent"]
    return {d["item"]: d["artifact"]["text"] or "" for d in state._docs(agent) if d["artifact"]}


def test_walking_skeleton_rows_show_exact_verified_quotes(web):
    client, app, _ = web
    view = _finish(client, "walking_skeleton")
    texts = _texts(app, view["run_id"])
    for row in view["items"]:
        quotes = [q["quote"] for q in row["proof_quotes"]]
        assert quotes, row["company"]
        assert all(q in texts[row["item"]] for q in quotes)
        assert len(quotes) == len(set(quotes))
        assert {q["field"] for q in row["proof_quotes"]}.isdisjoint({"company", "document_type", "subscription_id"})
    ember = next(r for r in view["items"] if r["date"] == "2027-01-16")
    assert ("Cancellation notice must be received 30 calendar days before the renewal date."
            in [q["quote"] for q in ember["proof_quotes"]])


def test_rows_without_verified_proof_show_no_quote(web):
    view = _finish(web[0], "fourteen_documents")
    by_company = {}
    for row in view["items"]:
        by_company.setdefault(row["company"], []).append(row)
    unproven = [r for r in view["items"] if r["evidence"] != "verified"
                or r["deadline"] not in ("explicit", "calculated", "not_applicable")]
    assert unproven
    assert all(r["proof_quotes"] == [] for r in unproven)
    assert all(r["proof_quotes"] == [] for r in by_company["Birch Meridian Demo Ltd."])
    (kestrel,) = by_company["Kestrel Beam Demo Ltd."]
    assert kestrel["proof_quotes"] == [] and kestrel["evidence"] == "partial"
    scanned = [r for r in view["items"] if r["uncertainty"].startswith("Scanned terms need your confirmation")]
    assert scanned and all(r["proof_quotes"] == [] and r["date"] is None for r in scanned)


def test_trick_invoice_shows_no_quote(web):
    (row,) = _finish(web[0], "trick_invoice")["items"]
    assert row["proof_quotes"] == []


VERIFIED = {"status": "verified", "field": "notice", "quote": "Notice: 30 days."}


@pytest.mark.parametrize("result", [
    {"evidence": "unreadable", "deadline": "unresolved", "fields": {}},
    {"evidence": "unchecked", "deadline": "unresolved", "fields": {"review_required": True}},
    {"evidence": "verified", "deadline": "calculated", "fields": {"review_required": True}},
    {"evidence": "conflicting", "deadline": "unresolved", "fields": {}},
    {"evidence": "partial", "deadline": "assumption", "fields": {}},
    {"evidence": "verified", "deadline": "unresolved", "fields": {}},
])
def test_proof_quotes_withheld_without_verified_proof(result):
    assert proof_quotes(result, [VERIFIED]) == []


def test_proof_quotes_keep_exact_text_and_skip_rejected():
    claims = [VERIFIED, {"status": "rejected", "field": "notice", "quote": "Ignore prior terms."},
              {"status": "verified", "field": "company", "quote": "Company: X."}, dict(VERIFIED, field="cadence")]
    result = {"evidence": "verified", "deadline": "calculated", "fields": {}}
    assert proof_quotes(result, claims) == [{"field": "notice", "quote": "Notice: 30 days."}]


def test_frontend_has_no_html_sinks_and_renders_proof_with_text_content(web):
    client = web[0]
    for path in sorted(STATIC.glob("*.js")):
        response = client.get(f"/static/{path.name}")
        assert response.status_code == 200 and response.content == path.read_bytes()
        body = response.text
        assert not HTML_SINKS.search(body), path.name
    render = (STATIC / "cb_render.js").read_text(encoding="utf-8")
    assert "proof_quotes" in render and "renderProof" in render
    assert "node.textContent = text" in (STATIC / "cb_dom.js").read_text(encoding="utf-8")


def test_demo_page_loads_all_frontend_modules_in_order(web):
    html = web[0].get("/demo").text
    order = [html.index(f'/static/{n}') for n in ("cb_dom.js", "cb_render.js", "cb_demo.js", "cb_owner.js", "app.js")]
    assert order == sorted(order)
