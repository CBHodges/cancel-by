"""Money direction on the web: owner toggle endpoint, split spend cards, badges, filter and a read-only /demo."""

import re
from pathlib import Path

import pytest

from direction_support import workspace
from web_support import build

STATIC = Path(__file__).resolve().parents[2] / "sprites" / "core" / "cancelby_core" / "web" / "static"


@pytest.fixture
def owner(tmp_path):
    return workspace(tmp_path)


def _text(fragment):
    return " ".join(re.sub(r"<[^>]+>", " ", fragment).split())


def _spend(html):
    return _text(re.search(r'<div class="kpis spend-kpis".*?\n</div>', html, re.S).group(0))


def _flip(client, item, value, headers):
    return client.post(f"/api/items/{item}/direction", json={"direction": value}, headers=headers)


def test_dashboard_splits_money_out_and_money_in(owner):
    client, _, _, _ = owner
    spend = _spend(client.get("/").text)
    assert "Annual Spend (Money Out) Total Annual Spend Tracked $1,548/yr $129/mo monthly equivalent · 1 contract" in spend
    assert "Renewing Soon ($ at risk) $1,548/yr" in spend
    assert "Annual Revenue (Money In) Total Annual Revenue Tracked $24,000/yr $2,000/mo monthly equivalent" in spend
    assert "Customer contracts 1 marked Money In" in spend and "No Cost / Neutral: 2 (in neither total)" in spend


def test_flip_moves_a_contract_from_spend_to_revenue_and_back(owner):
    client, _, csrf, ids = owner
    response = _flip(client, ids["ember"], "earning", csrf)
    assert response.status_code == 200
    body = response.json()
    assert (body["direction"], body["direction_label"], body["direction_source"]) == ("earning", "Money In", "override")
    assert body["summary"]["annual_text"] == "$0/yr" and body["summary"]["soon_text"] == "$0/yr"
    assert body["summary"]["revenue"]["annual_text"] == "$25,548/yr" and body["summary"]["revenue"]["customers"] == 2
    assert "Total Annual Revenue Tracked $25,548/yr" in _spend(client.get("/").text)
    back = _flip(client, ids["ember"], "auto", csrf).json()
    assert (back["direction"], back["direction_source"]) == ("paying", "auto")
    assert back["summary"]["annual_text"] == "$1,548/yr" and back["summary"]["revenue"]["annual_text"] == "$24,000/yr"


def test_flipping_to_neutral_removes_it_from_both_totals(owner):
    client, _, csrf, ids = owner
    body = _flip(client, ids["consulting"], "neutral", csrf).json()
    assert body["summary"]["revenue"]["annual"] == 0 and body["summary"]["annual"] == 154800
    assert body["summary"]["neutral"] == 3 and body["summary"]["revenue"]["customers"] == 0


def test_direction_endpoint_requires_owner_csrf_known_item_and_valid_value(owner):
    client, _, csrf, ids = owner
    item = ids["ember"]
    assert _flip(client, item, "earning", {}).status_code == 403
    assert _flip(client, item, "earning", {"X-CSRF-Token": "wrong"}).status_code == 403
    assert _flip(client, "ITEM-000000000000", "earning", csrf).status_code == 404
    for bad in ({"direction": "sideways"}, {}, {"direction": "paying", "extra": 1}, {"direction": None}):
        assert client.post(f"/api/items/{item}/direction", json=bad, headers=csrf).status_code == 422
    client.cookies.clear()
    assert _flip(client, item, "earning", csrf).status_code == 401
    assert _flip(client, item, "sideways", {}).status_code == 401
    assert client.get("/api/items").status_code == 401


def test_items_json_carries_direction_fields(owner):
    client, _, _, ids = owner
    rows = {r["item"]: r for r in client.get("/api/items").json()["items"]}
    assert rows[ids["consulting"]]["direction"] == "earning" and rows[ids["nda"]]["direction"] == "neutral"
    detail = client.get(f"/api/items/{ids['ember']}").json()
    assert detail["direction"] == "paying" and detail["direction_source"] == "auto" and detail["direction_reason"]


def test_dashboard_rows_have_badges_toggles_and_the_direction_filter(owner):
    client, _, _, ids = owner
    html = client.get("/").text
    rows = re.findall(r'<li class="toc-row has-cost.*?</li>', html, re.S)
    assert len(rows) == 6 and all("data-direction-badge" in r and "data-direction-item=" in r for r in rows)
    assert re.search(r'data-direction="earning".*?Money In</span>', html, re.S)
    controls = html[html.index('<div class="list-controls">'):html.index('<ul id="owner-toc"')]
    assert 'data-sort-target="owner-toc"' in controls and 'data-direction-target="owner-toc"' in controls
    for value, label in (("all", "All"), ("paying", "Money Out"), ("earning", "Money In")):
        assert f'data-direction-filter="{value}" aria-pressed="{"true" if value == "all" else "false"}">{label}' in html
    assert '<script src="/static/cb_direction.js" defer></script>' in html


def test_item_page_has_badge_toggle_and_reason(owner):
    client, _, csrf, ids = owner
    _flip(client, ids["consulting"], "paying", csrf)
    page = client.get(f"/items/{ids['consulting']}").text
    assert f'data-direction-item="{ids["consulting"]}"' in page and 'data-direction-badge' in page
    assert 'data-direction-set="paying"\n          aria-pressed="true"' in page
    assert "Money Out · Set by you" in page and 'data-direction-set="auto"' in page


def test_direction_script_uses_safe_dom_and_the_csrf_helper():
    script = (STATIC / "cb_direction.js").read_text(encoding="utf-8")
    assert 'send("POST", "/api/items/"' in script and "textContent" in script
    assert "innerHTML" not in script and "insertAdjacentHTML" not in script and "eval(" not in script


def test_public_demo_is_read_only_and_samples_show_only_money_out_or_neutral(tmp_path):
    client, _, _ = build(tmp_path, sync=False)
    response = client.get("/demo")
    html = response.text
    assert response.status_code == 200 and len(re.findall(r'data-sample="F\d\d"', html)) == 14
    assert "data-direction-item" not in html and "data-direction-set" not in html
    directions = re.findall(r'data-sample="F\d\d"[^>]*data-direction="(\w+)"', html, re.S)
    assert len(directions) == 14 and set(directions) <= {"paying", "neutral"} and "paying" in directions
    spend = _spend(html)
    assert "Total Annual Spend Tracked $12,545.88/yr" in spend
    assert "Annual Revenue (Money In)" not in spend and "Customer contracts" not in spend  # empty: hidden on /demo
    assert 'data-direction-target="sample-list"' in html and html.count("data-direction-badge") == 14
    assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", html) and " onclick=" not in html
    assert client.post("/api/items/DEMO-F05/direction", json={"direction": "earning"}).status_code == 401
