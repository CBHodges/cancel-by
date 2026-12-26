"""Dashboard KPI strip: counts come only from Table of Contents rows, and the page renders them."""

import pytest

from cancelby_core.web.kpis import summarize
from web_support import build, login


@pytest.fixture
def client(tmp_path):
    return build(tmp_path, ids=("F05", "F11"), as_of="2027-01-09")[:3]


def _row(date=None, days=None, quotes=()):
    return {"date": date, "days_remaining": days, "proof_quotes": [{"field": "f", "quote": q} for q in quotes]}


def test_summarize_counts_only_real_rows():
    rows = [_row("2027-01-16", 7, ("a", "b")), _row("2027-05-31", 142, ("c",)), _row("2026-12-01", -5, ("d",)),
            _row()]
    k = summarize(rows)
    assert k == {"documents": 4, "upcoming": 2, "urgent": 1, "proof_quotes": 4, "proven_rows": 3, "gaps": 1,
                 "sprites": 3}


def test_summarize_empty_is_all_zero():
    k = summarize([])
    assert (k["upcoming"], k["proof_quotes"], k["gaps"], k["documents"]) == (0, 0, 0, 0)


def test_dashboard_renders_kpi_strip(client):
    login(client[0], client[2])
    html = client[0].get("/").text
    for needle in ('id="kpi-upcoming"', "Verified proof quotes", "Honest gaps", "Sprites in pipeline"):
        assert needle in html


def test_demo_kpis_start_empty_until_a_run(client):
    html = client[0].get("/demo").text
    assert 'id="kpi-proof">—<' in html and "Run a scenario to see results" in html
