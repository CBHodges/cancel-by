"""Judge demo sample contracts: server-rendered for anonymous visitors, synthetic-only and isolated from owner data."""

import json
import re
import time

import pytest

from cancelby_core.web import demo_sample_rows, demo_samples, demo_samples_cache
from core_support import FIXTURES
from web_support import build

SINKS = ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function")


@pytest.fixture(scope="module")
def page(tmp_path_factory):
    client, app, _ = build(tmp_path_factory.mktemp("samples"), sync=False)
    response = client.get("/demo")
    return client, app, response


def _section(html):
    start = html.index('id="samples"')
    return html[start:html.index("</section>", start)]


def _row(html, key):
    match = re.search(r'<li [^>]*data-sample="' + key + r'".*?</li>', _section(html), re.S)
    assert match, key
    return match.group(0)


def test_anonymous_demo_html_contains_samples_at_top(page):
    _, _, response = page
    html = response.text
    assert response.status_code == 200 and "Signed in as owner" not in html
    assert html.index('id="about-h"') < html.index('id="demo-toc"') < html.index('id="samples"')
    assert len(re.findall(r'data-sample="F\d\d"', _section(html))) == 14
    assert "as of <span class=\"num\">2027-01-01</span> (simulated clock)" in html


def test_sample_row_shows_vendor_dates_notice_and_exact_quote(page):
    row = _row(page[2].text, "F05")
    assert "Ember Vale Demo Ltd." in row and "Cancel by 2027-01-16" in row and "15 days left" in row
    assert "2027-02-15" in row and "30 calendar days before renewal" in row
    assert "Cancellation notice must be received 30 calendar days before the renewal date." in row
    assert 'data-upcoming="1"' in row and 'data-review="0"' in row


def test_samples_keep_honest_gaps(page):
    html = page[2].text
    for key in ("F02", "F12"):
        row = _row(html, key)
        assert "Documents disagree" in row and "disputed by" in row and "No deadline selected" in row
        assert "proof-quote" not in row and 'data-review="1"' in row
    assert "Not stated in the document" in _row(html, "F11") and "badge-gray" in _row(html, "F11")
    assert "Does not auto-renew" in _row(html, "F10") and 'data-review="0"' in _row(html, "F10")
    assert "Hostile instructions" in _row(html, "F13") and "No deadline selected" in _row(html, "F13")
    f14 = _row(html, "F14")
    assert "badge-gray" in f14 and "proof-quote" not in f14 and 'data-review="1"' in f14


def test_sample_section_has_interactive_controls_and_no_owner_links(page):
    section = _section(page[2].text)
    for value in ("all", "upcoming", "review", "decided"):
        assert f'data-sample-filter="{value}"' in section
    assert section.count('data-sample-choice="keep"') == 14 and "data-sample-reset" in section
    assert "/items" not in section and "href=" not in section
    assert "data-action" not in section and "data-decision" not in section  # never wired to owner actions


def test_scenario_kpis_and_buttons_untouched(page):
    html = page[2].text
    assert 'id="kpi-proof">—<' in html and "Run a scenario to see results" in html
    assert 'data-scenario="fourteen_documents"' in html and 'id="timeline"' in html


def test_samples_never_read_owner_workspace_or_public_run_slots(tmp_path):
    client, app, _ = build(tmp_path, sync=True)
    owner_items = app.state.agent.items.items()

    class Forbidden:
        def __getattr__(self, name):
            raise AssertionError(f"public demo touched owner agent: {name}")

    app.state.agent = Forbidden()
    html = client.get("/demo").text
    assert html.count('data-sample="F') == 14 and app.state.demo.runs == {}
    assert len(owner_items) == 2


def test_samples_recompute_from_fixtures_without_seeding(monkeypatch):
    monkeypatch.setattr(demo_samples, "_CACHE", {})
    result = demo_samples.samples(FIXTURES)
    assert result["ready"] and len(result["rows"]) == 14 and result["summary"]["upcoming"] >= 8
    dates = [r["cancel_by"] for r in result["rows"] if r["cancel_by"]]
    assert dates == sorted(dates)


def test_samples_report_not_ready_honestly_on_failure(monkeypatch, tmp_path):
    monkeypatch.setattr(demo_samples, "_CACHE", {})
    monkeypatch.setattr(demo_samples_cache, "SNAPSHOT_PATH", tmp_path / "missing.json")
    monkeypatch.setattr(demo_samples, "_compute", lambda _dir: (_ for _ in ()).throw(RuntimeError("boom")))
    result = demo_samples.samples(FIXTURES, timeout=10)
    assert result == {"rows": [], "as_of": "2027-01-01", "ready": False, "summary": demo_sample_rows.summary([])}



def test_samples_cache_hit_serves_14_rows_instantly(monkeypatch):
    monkeypatch.setattr(demo_samples, "_CACHE", {})
    def forbidden(_dir):
        raise AssertionError("should not recompute")

    monkeypatch.setattr(demo_samples, "_compute", forbidden)
    start = time.monotonic()
    result = demo_samples.samples(FIXTURES, timeout=1)
    assert time.monotonic() - start < 1.0
    assert result["ready"] is True and len(result["rows"]) == 14


def test_samples_key_mismatch_recomputes_and_persists_disk_cache(monkeypatch, tmp_path):
    snapshot = tmp_path / "snapshot.json"
    fake = {"key": "F99", "vendor": "Stale Fake Row"}
    scenario, as_of = demo_samples.SCENARIO, demo_samples.AS_OF
    snapshot.write_text(json.dumps({"key": "wrong-key", "scenario": scenario, "as_of": as_of, "rows": [fake]}))
    good = demo_samples_cache.load(FIXTURES, scenario, as_of)[:1]
    monkeypatch.setattr(demo_samples_cache, "SNAPSHOT_PATH", snapshot)
    calls = []
    monkeypatch.setattr(demo_samples, "_compute", lambda _dir: calls.append(_dir) or [dict(r) for r in good])
    monkeypatch.setattr(demo_samples, "_CACHE", {})
    first = demo_samples.samples(FIXTURES, timeout=5, cache_dir=tmp_path)
    assert len(calls) == 1 and first["ready"] and first["rows"] == good and fake not in first["rows"]
    assert (tmp_path / demo_samples_cache.CACHE_FILENAME).is_file()
    monkeypatch.setattr(demo_samples, "_CACHE", {})
    second = demo_samples.samples(FIXTURES, timeout=5, cache_dir=tmp_path)
    assert len(calls) == 1 and second["ready"] and second["rows"] == good


def test_samples_snapshot_preserves_exact_quotes_and_honest_gaps():
    rows = demo_samples_cache.load(FIXTURES, demo_samples.SCENARIO, demo_samples.AS_OF)
    assert rows is not None and len(rows) == 14
    by_key = {row["key"]: row for row in rows}
    quote = "Cancellation notice must be received 30 calendar days before the renewal date."
    assert quote in [q["quote"] for q in by_key["F05"]["quotes"]]
    assert all(row["quotes"] for row in rows if row["proven"])
    for key in ("F02", "F12", "F13", "F14"):
        assert by_key[key]["quotes"] == [] and by_key[key]["proven"] is False

@pytest.mark.parametrize("fields,toc,expected", [
    ({"notice_value": 1, "notice_unit": "calendar_months"}, {}, "1 calendar month before renewal"),
    ({"notice_value": 30, "notice_unit": "calendar_days", "method": "ocr"}, {},
     "30 calendar days before renewal (OCR, unconfirmed)"),
    ({}, {"deadline": "not_applicable"}, "Not applicable: does not auto-renew"),
    ({"original_time": "00:30", "original_zone": "Asia/Tokyo"}, {"deadline": "explicit", "date": "2027-01-08"},
     "Fixed cutoff 2027-01-08 00:30 Asia/Tokyo"),
    ({"auto_renewal": True}, {}, "Not stated in the document"),
])
def test_notice_text(fields, toc, expected):
    assert demo_sample_rows.notice_text(fields, toc) == expected


@pytest.mark.parametrize("fields,expected", [
    ({"auto_renewal": True, "billing_cycle": "annual"}, "Auto-renews annually"),
    ({"auto_renewal": True, "billing_cycle": "monthly"}, "Auto-renews monthly"),
    ({"auto_renewal": True}, "Auto-renews"),
    ({"auto_renewal": False, "billing_cycle": "annual"}, "Does not auto-renew"),
])
def test_renews_text_reads_naturally(fields, expected):
    assert demo_sample_rows.renews_text(fields, {}) == expected


def test_sample_filters_wrap_in_a_row():
    css = (demo_sample_rows.__file__.rsplit("demo_sample_rows.py", 1)[0] + "static/cb_samples.css")
    text = open(css, encoding="utf-8").read()
    assert "flex-wrap: wrap" in text.split(".segmented.samples-filter {", 1)[1].split("}", 1)[0]
    assert "max-content" not in text

def test_sample_script_is_external_and_has_no_html_sinks(page):
    client, _, response = page
    script = client.get("/static/cb_samples.js")
    assert script.status_code == 200 and 'src="/static/cb_samples.js"' in response.text
    assert not [s for s in SINKS if s in script.text]
    assert "fetch(" not in script.text  # choices stay in the visitor's browser
    assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", response.text) and " style=" not in response.text
    assert client.get("/static/cb_samples.css").status_code == 200


def test_owner_wiring_ignores_sample_rows_with_data_review(page):
    client, _, response = page
    script = client.get("/static/app.js")
    assert script.status_code == 200
    assert "button[data-decision],button[data-review],button[data-action]" in script.text
    assert '"[data-decision],[data-review],[data-action]"' not in script.text  # would bind sample <li> rows
    assert re.search(r'<li [^>]*data-sample="F05"[^>]*data-review="0"', _section(response.text))
