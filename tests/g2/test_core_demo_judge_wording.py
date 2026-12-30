"""Judge demo wording: what is live, the honest notifier line, the badge legend, the demo-only Money In hiding
and the counting-policy line kept out of the displayed proof."""

import re
from pathlib import Path

import pytest

from cancelby_core.engine.outcome import RULE_VERSION
from cancelby_core.web import demo_sample_rows
from cancelby_core.web.demo import NOTE
from web_support import build, login

STATIC = Path(__file__).resolve().parents[2] / "sprites" / "core" / "cancelby_core" / "web" / "static"
LIVE_LINE = ("Ask Your Contracts uses live Pinecone. Play Daily Briefing uses live Deepgram. The sample run uses the "
             "real reader code, and labels Box, Gemini, and email as simulated.")


@pytest.fixture(scope="module")
def html(tmp_path_factory):
    client, _, _ = build(tmp_path_factory.mktemp("judge-wording"), sync=False)
    return client.get("/demo").text


def _text(fragment):
    return " ".join(re.sub(r"<[^>]+>", " ", fragment).split())


def test_live_line_sits_under_the_scenario_buttons(html):
    panel = html[html.index('<section id="try-agent"'):html.index('id="run-results"')]
    assert LIVE_LINE in _text(panel)
    assert panel.index("data-scenario=") < panel.index("live Pinecone") < panel.index('id="demo-status"')
    assert "Click a button. The agent runs in its own sandbox. No login." in panel


def test_notifier_wording_is_honest(html):
    assert "previewed and logged" in NOTE and "No email is sent and no calendar event is created" in NOTE
    assert "delivers to the owner" not in NOTE
    rail = html[html.index('class="sprite-rail"'):html.index("</ol>", html.index('class="sprite-rail"'))]
    assert "8:00 AM ET morning check · Box reminder log" in rail and "Gmail" not in rail


def test_demo_legend_explains_proven_and_open(html):
    legend = _text(re.search(r'<p class="legend">.*?</p>', html[html.index('id="res-h"'):], re.S).group(0))
    assert legend == "Proven the date is backed by an exact quote from the document Open no decision yet"


def test_demo_run_rows_say_proven_and_hide_counting_policy():
    render = (STATIC / "cb_render.js").read_text(encoding="utf-8")
    assert 'text === "Verified" ? "Proven" : text' in render and "demoStatusText(row.uncertainty)" in render
    assert '["counting_policy", "counting policy"]' in render and "const quotes = shownQuotes(row);" in render
    demo = (STATIC / "cb_demo.js").read_text(encoding="utf-8")
    assert "shownQuotes(r).length" in demo and "r.proof_quotes.length" not in demo


def test_demo_hides_empty_money_in_but_keeps_money_out(html):
    costs = html[html.index('id="sample-costs"'):html.index('id="samples"')]
    assert "Annual Revenue (Money In)" not in costs and 'data-revenue="annual"' not in costs
    assert "Annual Spend (Money Out)" in costs and "Renewing Soon ($ at risk)" in costs and "Not in totals" in costs


def test_owner_dashboard_still_shows_money_in(tmp_path):
    client, _, creds = build(tmp_path, ids=("F05", "F11"))
    login(client, creds)
    page = client.get("/").text
    assert "Annual Revenue (Money In)" in page and 'data-revenue="annual"' in page


def test_sample_rows_drop_counting_policy_quotes_only():
    toc = {"item": "i1", "evidence": "verified", "deadline": "calculated", "source_fixture": "F05_x.txt",
           "proof_quotes": [{"field": "notice", "quote": "Notice: 30 days."},
                            {"field": "counting_policy", "quote": "For this demonstration contract, subtract 5 days."}]}
    row = demo_sample_rows.row(toc, {})
    assert row["quotes"] == [{"field": "notice", "quote": "Notice: 30 days."}] and row["proven"] is True


def test_sample_quote_count_matches_what_is_displayed(html):
    shown = re.search(r"<strong class=\"num\">(\d+)</strong> verified quotes", html)
    listed = html[html.index('id="sample-list"'):]
    assert shown and int(shown.group(1)) == listed.count('<blockquote class="proof-quote">') > 0
    assert "counting policy" not in listed and "For this demonstration" not in listed


def test_rule_version_names_only_the_rules():
    assert RULE_VERSION == "12.1-12.12/1.0"
