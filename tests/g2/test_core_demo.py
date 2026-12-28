"""Judge demo: public no-login access, live 8-step Agent Timeline with modes, isolation and bounds."""

import time

import pytest

from cancelby_core.pipeline.timeline import MODES, STEPS
from web_support import build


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


def test_demo_page_is_public_and_lists_scenarios(web):
    html = web[0].get("/demo").text
    assert "Quick Demo: 2 Contracts" in html and "Security Test: Fake Invoice Trap" in html
    assert "/login" not in web[0].get("/demo", follow_redirects=False).headers.get("location", "")


def test_walking_skeleton_demo_runs_all_steps_with_modes(web):
    view = _finish(web[0], "walking_skeleton")
    assert view["error"] is None and view["simulated_clock"] is True
    steps = [e["step"] for e in view["events"]]
    assert set(steps) == set(STEPS) and steps[0] == "box_watch" and steps[-1] == "alert"
    assert all(e["mode"] in MODES for e in view["events"])
    alert = next(e for e in view["events"] if e["step"] == "alert")
    assert alert["mode"] == "simulated" and "No email is sent" in alert["detail"]["note"]
    dates = {row["company"]: row["date"] for row in view["items"]}
    assert "2027-01-16" in dates.values() and "2027-05-31" in dates.values()


def test_demo_uses_no_live_actions(web):
    view = _finish(web[0], "walking_skeleton")
    assert not [e for e in view["events"] if e["mode"] == "live"]


def test_trick_invoice_produces_no_deadline_and_quarantines_injection(web):
    view = _finish(web[0], "trick_invoice")
    (row,) = view["items"]
    assert row["date"] is None and row["color"] == "gray"
    assert not view["alert_preview"]


def test_demo_never_touches_owner_workspace(web):
    client, app, _ = web
    _finish(client, "walking_skeleton")
    assert app.state.agent.items.items() == []


def test_demo_incremental_polling_with_after(web):
    view = _finish(web[0], "walking_skeleton")
    last = view["events"][-1]["seq"]
    again = web[0].get(f"/demo/api/runs/{view['run_id']}?after={last}").json()
    assert again["events"] == []
    middle = web[0].get(f"/demo/api/runs/{view['run_id']}?after={view['events'][2]['seq']}").json()
    assert len(middle["events"]) == len(view["events"]) - 3


@pytest.mark.parametrize("body,code", [({"scenario": "drop_tables"}, 404), ({"scenario": "Bad-Name!"}, 422)])
def test_unknown_or_malformed_scenario_rejected(web, body, code):
    assert web[0].post("/demo/api/runs", json=body).status_code == code


def test_unknown_run_404(web):
    assert web[0].get("/demo/api/runs/RUN-NOPE").status_code == 404


def test_demo_busy_returns_429(web):
    demo = web[1].state.demo
    for _ in range(2):
        assert demo.active.acquire(blocking=False)
    try:
        assert web[0].post("/demo/api/runs", json={"scenario": "trick_invoice"}).status_code == 429
    finally:
        demo.active.release()
        demo.active.release()
