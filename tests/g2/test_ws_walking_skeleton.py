"""T_SLICE / Gate G1A Walking Skeleton: F05 @ 2027-01-09 -> 2027-01-16 and WS01 -> 2027-05-31, end to end."""

import json
import subprocess
import sys

import pytest

import walking_skeleton


@pytest.fixture(scope="module")
def f05(tmp_path_factory):
    return walking_skeleton.run(["F05"], "2027-01-09", tmp_path_factory.mktemp("ws-f05"))


@pytest.fixture(scope="module")
def ws01(tmp_path_factory):
    return walking_skeleton.run(["WS01"], "2027-01-01", tmp_path_factory.mktemp("ws-ws01"))


def test_f05_gate_holds(f05):
    assert walking_skeleton.gate_holds(f05)


def test_f05_cancel_by_and_days_remaining(f05):
    (row,) = f05["rows"]
    assert (row["date"], row["days_remaining"], row["evidence"], row["deadline"]) == (
        "2027-01-16", 7, "verified", "calculated")
    assert f05["dashboard_shows"] == {"2027-01-16": True} and f05["quote_highlighted"]


def test_f05_every_hop_recorded_in_order(f05):
    steps = [h["step"] for h in f05["hops"]]
    for step in ("box_watch", "quarantine_read", "checkpoint_wipe", "gemini_extraction", "quote_proof",
                 "date_math", "box_audit_log"):
        assert step in steps
    assert steps.index("quarantine_read") < steps.index("checkpoint_wipe") < steps.index("quote_proof")


def test_f05_reader_reset_and_clean(f05):
    assert f05["reader_resets"] == 1 and not f05["reader_dirty"]


def test_f05_one_email_one_event_and_duplicate_prevented(f05):
    assert f05["notifier_runs"] == ["completed", "duplicate"]
    assert (f05["messages"], f05["events"]) == (1, 1)
    assert f05["message_recipients"] == ["owner-demo@cancelby-demo.example.invalid"]
    assert f05["box_logs"] == ["morning-check-2027-01-09.json"]
    assert f05["last_successful_run"]["logical_date"] == "2027-01-09"


def test_ws01_gate_holds_with_expected_date(ws01):
    assert walking_skeleton.gate_holds(ws01)
    (row,) = ws01["rows"]
    assert row["date"] == "2027-05-31" and ws01["dashboard_shows"]["2027-05-31"]


def test_ws01_far_deadline_creates_event_without_email(ws01):
    assert ws01["notifier_runs"] == ["completed", "duplicate"]
    assert ws01["events"] == 1 and ws01["messages"] == 0


def test_gate_fails_when_expected_date_missing(f05):
    broken = dict(f05, rows=[dict(f05["rows"][0], date="2027-01-17")])
    assert not walking_skeleton.gate_holds(broken)


@pytest.mark.parametrize("fixture,as_of", [("F05", "2027-01-09"), ("WS01", "2027-01-01")])
def test_cli_exits_zero_and_reports_pass(repo_root, fixture, as_of):
    proc = subprocess.run([sys.executable, str(repo_root / "scripts" / "walking_skeleton.py"), "--fixture", fixture,
                           "--as-of", as_of], capture_output=True, text=True, timeout=300, cwd=repo_root)
    assert proc.returncode == 0, proc.stderr[-2000:]
    assert json.loads(proc.stdout)["gate"] == "PASS"
