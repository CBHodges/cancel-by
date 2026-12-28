"""Owner Delete on the pages: buttons on dashboard rows and the item view, live totals, and a /demo with no Delete."""

import re
from pathlib import Path

import pytest

from web_support import build, login

STATIC = Path(__file__).resolve().parents[2] / "sprites" / "core" / "cancelby_core" / "web" / "static"


@pytest.fixture
def owner(tmp_path):
    client, app, creds = build(tmp_path, ids=("F05", "F10", "F11", "F13"))
    return client, app, login(client, creds)


def _text(fragment):
    return " ".join(re.sub(r"<[^>]+>", " ", fragment).split())


def _spend(html):
    return _text(re.search(r'<div class="kpis spend-kpis".*?\n</div>', html, re.S).group(0))


def _ember(client):
    return next(r for r in client.get("/api/items").json()["items"] if r["company"] == "Ember Vale Demo Ltd.")


def test_dashboard_rows_and_item_page_have_a_delete_button(owner):
    client, _, _ = owner
    html = client.get("/").text
    rows = re.findall(r'<li class="toc-row has-cost.*?</li>', html, re.S)
    assert len(rows) == 4 and all('class="btn btn-sm btn-danger" data-delete-item="ITEM-' in r for r in rows)
    assert 'data-delete-name="Ember Vale Demo Ltd."' in html and 'id="toc-status"' in html
    item = _ember(client)["item"]
    page = client.get(f"/items/{item}").text
    assert f'data-delete-item="{item}"' in page and 'data-delete-after="home"' in page
    assert 'id="delete-status"' in page and '<script src="/static/cb_delete.js" defer></script>' in page


def test_delete_script_confirms_and_uses_safe_dom_only():
    script = (STATIC / "cb_delete.js").read_text(encoding="utf-8")
    assert '"Are you sure you want to delete " + name + "? This cannot be undone."' in script
    assert "window.confirm(" in script and 'send("DELETE"' in script and "button.disabled = true" in script
    assert "innerHTML" not in script and "insertAdjacentHTML" not in script and "eval(" not in script
    assert '"X-CSRF-Token": csrf()' in (STATIC / "cb_dom.js").read_text(encoding="utf-8")


def test_spend_totals_and_counts_update_after_deleting_a_priced_contract(owner):
    client, _, csrf = owner
    html = client.get("/").text
    assert "Total Annual Spend Tracked $1,548/yr $129/mo" in _spend(html) and "of 4 documents" in html
    assert client.delete(f"/api/items/{_ember(client)['item']}", headers=csrf).status_code == 200
    html = client.get("/").text
    spend = _spend(html)
    assert "Total Annual Spend Tracked $0/yr" in spend and "Renewing Soon ($ at risk) $0/yr" in spend
    assert "One-time costs (separate): $5,000" in spend and "of 3 documents" in html
    assert "Ember Vale Demo Ltd." not in html
    assert len(re.findall(r'<li class="toc-row has-cost', html)) == 3


def test_deleting_every_contract_shows_the_empty_state(owner):
    client, _, csrf = owner
    for row in client.get("/api/items").json()["items"]:
        assert client.delete(f"/api/items/{row['item']}", headers=csrf).status_code == 200
    html = client.get("/").text
    assert "No documents yet." in html and "data-delete-item" not in html


def test_public_demo_shows_every_sample_and_no_delete_button(tmp_path):
    client, _, _ = build(tmp_path, sync=False)
    html = client.get("/demo").text
    assert len(re.findall(r'data-sample="F\d\d"', html)) == 14
    assert "data-delete-item" not in html and "btn-danger" not in html
    for path in ("/api/items/DEMO-F05", "/api/items/ITEM-000000000000"):
        assert client.delete(path).status_code == 401
        assert client.delete(path, headers={"X-CSRF-Token": "guess"}).status_code == 401


def test_demo_stays_free_of_delete_controls_for_a_signed_in_owner(owner):
    client, app, csrf = owner
    html = client.get("/demo").text
    assert "data-delete-item" not in html and len(re.findall(r'data-sample="F\d\d"', html)) == 14
    assert client.delete("/api/items/DEMO-F05", headers=csrf).status_code == 404  # demo samples are not owner data
    assert len(app.state.agent.items.items()) == 4
