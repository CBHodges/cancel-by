"""Judge demo: plain-English scenario buttons and the live run output placed inline under them, hidden until run."""

import re

import pytest

from cancelby_core.web.demo import SCENARIOS
from web_support import build

BUTTONS = {
    "walking_skeleton": ("Quick Demo: 2 Contracts",
                         "Watch the agent read 2 sample contracts and prove each cancel-by date"),
    "trick_invoice": ("Security Test: Fake Invoice Trap",
                      "A fake invoice tries to trick the agent. It refuses to invent a deadline."),
    "fourteen_documents": ("Full Scan: All 14 Contracts",
                           "Scans every sample contract, flags missing dates, and builds morning alerts"),
}
RESULT_MARKERS = ('id="run-results"', 'id="demo-status-results"', 'id="about-h"', 'id="kpi-upcoming"',
                  'id="kpi-proof"', 'id="kpi-gaps"', 'class="sprite-rail"', 'id="demo-toc"', 'id="demo-alerts"',
                  'id="timeline"')


@pytest.fixture(scope="module")
def html(tmp_path_factory):
    client, _, _ = build(tmp_path_factory.mktemp("results-inline"), sync=False)
    return client.get("/demo").text


def _button(page, key):
    return re.search(r'<button [^>]*data-scenario="' + key + r'".*?</button>', page, re.S).group(0)


def test_scenario_buttons_show_plain_english_titles_and_subtitles(html):
    for key, (title, summary) in BUTTONS.items():
        button = _button(html, key)
        assert f'<span class="seg-title">{title}</span>' in button
        assert f'<span class="seg-sub">{summary}</span>' in button
        assert 'class="seg-meta">as of <span class="num">' in button
        assert SCENARIOS[key]["title"] == title and SCENARIOS[key]["summary"] == summary


def test_results_block_sits_under_the_buttons_before_samples(html):
    buttons_end = html.index('id="demo-status"')
    samples = html.index('id="samples"')
    for marker in RESULT_MARKERS:
        assert buttons_end < html.index(marker) < samples, marker
    panel = html[html.index('<section id="try-agent"'):samples]
    assert all(marker in panel for marker in RESULT_MARKERS)
    assert html.index('id="run-results"') < html.index('id="ask-form"') < samples
    assert html.index('id="smart-agent"') > samples


def test_results_block_is_hidden_on_initial_load_with_a_hide_button(html):
    opening = re.search(r'<section id="run-results"[^>]*>', html).group(0)
    assert re.search(r"\shidden(\s|>)", opening)
    block = html[html.index('<section id="run-results"'):html.index('id="timeline"')]
    assert "data-results-hide" in block and "Hide results" in block
    assert 'href="#run-results"' not in html and "try-jump" not in html


def test_results_css_and_js_reveal_hide_and_plain_status(tmp_path):
    client, _, _ = build(tmp_path, sync=False)
    css = client.get("/static/cb_try.css").text
    assert ".run-results[hidden] { display: none !important; }" in css and ".seg-sub" in css
    js = client.get("/static/cb_demo.js").text
    assert "function showResults()" in js and "function hideResults()" in js
    assert "prefers-reduced-motion: reduce" in js and '"Running " + title' in js
    assert '"Running " + scenario' not in js
    assert "hideResults" in client.get("/static/app.js").text


def test_no_duplicate_ids_on_demo_page(html):
    ids = re.findall(r'\sid="([^"]+)"', html)
    duplicates = sorted({i for i in ids if ids.count(i) > 1})
    assert duplicates == []
    for marker in RESULT_MARKERS:
        assert html.count(marker) == 1, marker


def test_results_status_is_not_repeated_and_explainer_is_folded(html):
    status = re.search(r'<p id="demo-status-results"[^>]*>', html).group(0)
    assert re.search(r"\shidden(\s|>)", status) and 'aria-hidden="true"' in status
    block = html[html.index('<section id="run-results"'):html.index('id="kpi-upcoming"')]
    details = re.search(r'<details class="how-run">(.*?)</details>', block, re.S)
    assert details and "<summary>How this demo run works</summary>" in details.group(1)
    assert "No login needed." in details.group(1) and "<details class=\"how-run\" open" not in block
    assert block.count('class="fine"') == 1


def test_show_results_scrolls_buttons_under_sticky_header(tmp_path):
    client, _, _ = build(tmp_path, sync=False)
    js = client.get("/static/cb_demo.js").text
    body = js[js.index("function showResults()"):js.index("function hideResults()")]
    assert 'document.querySelector(".try-scenarios")' in body and "window.scrollTo(" in body
    assert "scenarioScrollTop()" in body and 'behavior: reduce ? "auto" : "smooth"' in body
    assert "innerHeight" not in body, "scroll must run on every scenario click, not only when off-screen"
    helper = js[js.index("function scenarioScrollTop()"):js.index("function showResults()")]
    assert 'querySelector("header.site")' in helper and "+ 10" in helper
    css = client.get("/static/cb_try.css").text
    assert "#demo-status-results { display: none !important; }" in css
    assert ".how-run summary" in css
