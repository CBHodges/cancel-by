"""T_RECOVER: run keys, duplicate lock, missed-run catch-up, fail-closed projections and Box log recovery."""

from datetime import timedelta

import pytest

from cancelby_notifier.box_log import LocalBoxLog
from notifier_support import Harness, day, et, item, projection


def test_run_key_and_completion(tmp_path):
    h = Harness(tmp_path)
    record = h.run(et(2027, 1, 9))
    assert record["run_key"] == "morning-check:2027-01-09" and record["status"] == "completed"
    assert record["trigger"] == "schedule" and h.store.completed_runs(day("2027-01-09")) == 1


def test_second_run_same_day_is_duplicate_noop(tmp_path):
    h = Harness(tmp_path)
    h.run(et(2027, 1, 9))
    again = h.run(et(2027, 1, 9, 10), trigger="manual_demo")
    assert again["status"] == "duplicate" and again["messages_sent"] == 0
    assert len(h.fetches) == 1 and len(h.gmail.messages()) == 1
    assert h.store.completed_runs(day("2027-01-09")) == 1


def test_skipped_morning_detected_and_caught_up(tmp_path):
    h = Harness(tmp_path)
    h.run(et(2027, 1, 7))
    record = h.run(et(2027, 1, 9, 9, 0))  # Jan 8 never ran; Jan 9 resumes an hour late
    assert record["missed_run_detected"] is True and record["missed_days"] == ["2027-01-08"]
    assert record["trigger"] == "catch_up" and record["status"] == "completed"
    statuses = {r["logical_date"]: r["status"] for r in h.store.runs()}
    assert statuses == {"2027-01-07": "completed", "2027-01-08": "missed", "2027-01-09": "completed"}


def test_late_scheduled_run_becomes_catch_up(tmp_path):
    h = Harness(tmp_path)
    record = h.run(et(2027, 1, 9, 9, 0))
    assert record["trigger"] == "catch_up" and record["missed_run_detected"] is True


def test_on_time_run_not_flagged(tmp_path):
    h = Harness(tmp_path)
    h.run(et(2027, 1, 8))
    record = h.run(et(2027, 1, 9, 8, 5))
    assert record["missed_run_detected"] is False and record["trigger"] == "schedule"


def test_one_completed_run_per_day_over_a_week(tmp_path):
    h = Harness(tmp_path)
    start = et(2027, 1, 3)
    for offset in range(7):
        for minutes in (0, 30, 600):
            h.run(start + timedelta(days=offset, minutes=minutes))
    for offset in range(7):
        assert h.store.completed_runs((start + timedelta(days=offset)).date()) == 1


@pytest.mark.parametrize("now, expected", [
    (et(2027, 3, 14, 8, 0), "2027-03-14"), (et(2027, 3, 14, 7, 59), "2027-03-13"),
    (et(2027, 11, 7, 8, 0), "2027-11-07"), (et(2027, 11, 7, 1, 30), "2027-11-06"),
])
def test_dst_days_run_once(tmp_path, now, expected):
    h = Harness(tmp_path)
    assert h.run(now)["logical_date"] == expected
    assert h.run(now)["status"] == "duplicate"


def test_running_lock_blocks_concurrent_run(tmp_path):
    h = Harness(tmp_path)
    assert h.store.acquire_run("morning-check:2027-01-09", day("2027-01-09"), "schedule", et(2027, 1, 9)) \
        == "acquired"
    record = h.run(et(2027, 1, 9, 8, 10))
    assert record["status"] == "locked" and h.fetches == [] and h.gmail.messages() == []


def test_stale_lock_taken_over(tmp_path):
    h = Harness(tmp_path)
    h.store.acquire_run("morning-check:2027-01-09", day("2027-01-09"), "schedule", et(2027, 1, 9))
    record = h.run(et(2027, 1, 9, 9, 0))
    assert record["status"] == "completed" and record["takeover"] is True


def _fixed(proj):
    return lambda logical_day: proj


@pytest.mark.parametrize("bad, reason", [
    (projection([item()], "2027-01-08"), "logical_day_mismatch"),
    ({"version": "1.0", "job": "J1", "logical_day": "2027-01-09", "state_revision": 1,
      "items": [], "recipients": ["x@example.invalid"]}, "schema_invalid"),
    (projection([dict(item(), url="https://example.invalid")], "2027-01-09"), "schema_invalid"),
    (projection([item(), item()], "2027-01-09"), "schema_invalid"),
    (projection([item(deadline="2027-02-30")], "2027-01-09"), "schema_invalid"),
    ("not a projection", "schema_invalid"),
])
def test_invalid_projection_fails_closed(tmp_path, bad, reason):
    h = Harness(tmp_path)
    record = h.run(et(2027, 1, 9), fetch_projection=_fixed(bad))
    assert record["status"] == "failed" and record["reason"] == reason
    assert h.gmail.messages() == [] and h.calendar.events() == []


def test_stale_state_revision_fails_closed(tmp_path):
    h = Harness(tmp_path)
    h.rev = 5
    h.run(et(2027, 1, 9))
    h.rev = 4
    record = h.run(et(2027, 1, 10))
    assert record["status"] == "failed" and record["reason"] == "stale_state_revision"
    assert len(h.gmail.messages()) == 1


def test_replayed_job_fails_closed(tmp_path):
    h = Harness(tmp_path)
    first = projection([item()], "2027-01-09", job="JOB-A")
    h.run(et(2027, 1, 9), fetch_projection=_fixed(first))
    replay = projection([item(deadline="2027-01-10")], "2027-01-10", job="JOB-A")
    record = h.run(et(2027, 1, 10), fetch_projection=_fixed(replay))
    assert record["reason"] == "duplicate_job" and len(h.gmail.messages()) == 1


def test_fetch_error_fails_closed_and_retry_succeeds(tmp_path):
    h = Harness(tmp_path)

    def broken(logical_day):
        raise ConnectionError("core asleep")

    assert h.run(et(2027, 1, 9), fetch_projection=broken)["reason"] == "fetch_failed:ConnectionError"
    assert h.run(et(2027, 1, 9, 8, 30))["status"] == "completed"
    assert h.store.completed_runs(day("2027-01-09")) == 1


class _BrokenBox(LocalBoxLog):
    def write(self, name, record):
        raise ConnectionError("box unavailable")


def test_box_log_failure_kept_and_recovered(tmp_path):
    h = Harness(tmp_path)
    first = h.run(et(2027, 1, 9), box_log=_BrokenBox(tmp_path / "x"))
    assert first["box_log"] == "pending" and len(h.store.pending_logs()) == 1
    second = h.run(et(2027, 1, 10))
    assert second["log_recovered"] == 1 and h.store.pending_logs() == []
    names = sorted(p.name for p in (tmp_path / "box" / "reminder-log").iterdir())
    assert names == ["morning-check-2027-01-09.json", "morning-check-2027-01-10.json"]


def test_box_log_shape(tmp_path):
    import json
    h = Harness(tmp_path)
    h.run(et(2027, 1, 9))
    log = json.loads((tmp_path / "box" / "reminder-log" / "morning-check-2027-01-09.json").read_text())
    assert set(log) == {"run_key", "logical_date", "trigger", "started_at", "finished_at", "status",
                        "reminders", "gmail_deliveries", "calendar_deliveries"}
    assert log["gmail_deliveries"][0]["recipient_locked_owner"] is True
    assert log["calendar_deliveries"][0]["event_key"] == "cancelby-EMBER-DAYS-05"


def test_failed_run_is_logged_to_box(tmp_path):
    h = Harness(tmp_path)
    h.run(et(2027, 1, 9), fetch_projection=_fixed("bad"))
    log = (tmp_path / "box" / "reminder-log" / "morning-check-2027-01-09.json").read_text()
    assert '"status": "failed"' in log


def test_report_payload(tmp_path):
    h = Harness(tmp_path)
    reports = []
    h.run(et(2027, 1, 9), report=reports.append)
    assert reports == [{"run_key": "morning-check:2027-01-09", "logical_date": "2027-01-09",
                        "status": "completed", "trigger": "schedule", "finished_at": "2027-01-09T13:00:00+00:00"}]


def test_report_failure_does_not_undo_run(tmp_path):
    h = Harness(tmp_path)

    def boom(payload):
        raise ConnectionError("core asleep")

    record = h.run(et(2027, 1, 9), report=boom)
    assert record["status"] == "completed" and record["report_error"] is True


def test_sleep_if_woken_calls_sleeper(tmp_path):
    h = Harness(tmp_path)
    calls = []
    record = h.run(et(2027, 1, 9), sleeper=lambda: calls.append(1), woken_by_schedule=True)
    assert calls == [1] and record["slept"] is True


def test_already_awake_sprite_does_not_sleep(tmp_path):
    h = Harness(tmp_path)
    calls = []
    record = h.run(et(2027, 1, 9), sleeper=lambda: calls.append(1), woken_by_schedule=False)
    assert calls == [] and record["slept"] is False


def test_duplicate_run_still_returns_to_sleep(tmp_path):
    h = Harness(tmp_path)
    h.run(et(2027, 1, 9))
    calls = []
    h.run(et(2027, 1, 9, 8, 1), sleeper=lambda: calls.append(1), woken_by_schedule=True)
    assert calls == [1]


def test_unknown_trigger_rejected(tmp_path):
    with pytest.raises(ValueError):
        Harness(tmp_path).run(et(2027, 1, 9), trigger="cron")


def test_all_channels_off_still_completes(tmp_path):
    h = Harness(tmp_path, gmail=False, calendar=False)
    record = h.run(et(2027, 1, 9))
    assert record["status"] == "completed" and record["box_log"] == "written"
