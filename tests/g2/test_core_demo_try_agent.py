"""Judge demo first screen: the "Try the Live Agent" panel (with its inline run results) comes first, then the
cost summary, then the sample contracts."""

import re

import pytest

from web_support import build, login

SINGLE_IDS = ("try-agent", "demo-status", "demo-status-results", "ask-form", "ask-q", "ask-answer", "ask-results",
              "briefing-audio", "briefing-status", "samples", "sample-list", "demo-toc", "timeline", "run-results")


@pytest.fixture(scope="module")
def html(tmp_path_factory):
    client, _, _ = build(tmp_path_factory.mktemp("try-agent"), sync=False)
    return client.get("/demo").text


def _panel(page):
    start = page.index('<section id="try-agent"')
    return page[start:page.index('<section id="samples"', start)]


def test_try_agent_panel_order(html):
    order = ['class="page-head"', 'id="try-agent"', 'id="about-h"', 'id="demo-toc"', 'id="sample-costs"',
             "spend-kpis", 'id="samples"', 'id="sample-list"', 'id="smart-agent"']
    positions = [html.index(marker) for marker in order]
    assert positions == sorted(positions)


def test_try_agent_panel_holds_every_live_control(html):
    panel = _panel(html)
    for scenario in ("walking_skeleton", "trick_invoice", "fourteen_documents"):
        assert f'data-scenario="{scenario}"' in panel
    assert "Quick Demo: 2 Contracts" in panel and "Security Test: Fake Invoice Trap" in panel
    assert 'id="ask-form"' in panel and 'id="ask-q"' in panel and panel.count("data-ask-example=") == 4
    assert 'data-partner="briefing"' in panel and "Play Daily Briefing" in panel
    assert 'data-briefing-url="/api/demo/briefing/audio"' in panel and 'id="voice-file"' not in panel
    assert 'id="demo-status"' in panel and 'id="run-results"' in panel


def test_controls_are_moved_not_copied(html):
    for element_id in SINGLE_IDS:
        assert html.count(f'id="{element_id}"') == 1, element_id
    ids = re.findall(r'\sid="([^"]+)"', html)
    assert len(ids) == len(set(ids))
    assert html.count("data-scenario=") == 3 and html.count('data-partner="briefing"') == 1


def test_compact_cost_strip_keeps_every_number(html):
    costs = html[html.index('id="sample-costs"'):html.index('id="samples"')]
    assert costs.count('class="kpi-more"') == 2 and "How it is counted" in costs
    for key in ("annual", "soon", "unpriced", "one-time", "cancel", "neutral"):
        assert f'data-spend="{key}"' in costs
    assert "Plan to cancel, one-time costs" in costs and "next 30 days" in costs


def test_try_agent_stylesheet_is_served(tmp_path):
    client, _, _ = build(tmp_path, sync=False)
    assert '<link rel="stylesheet" href="/static/cb_try.css">' in client.get("/demo").text
    css = client.get("/static/cb_try.css")
    assert css.status_code == 200 and ".try-agent" in css.text and "@media (max-width: 64rem)" in css.text


def test_owner_dashboard_spend_is_unchanged(tmp_path):
    client, _, creds = build(tmp_path, ids=("F05", "F11"))
    login(client, creds)
    page = client.get("/").text
    assert "spend-kpis" in page and 'class="kpi-more"' not in page and 'id="try-agent"' not in page
    assert page.count('<p class="kpi-def">') == 5
