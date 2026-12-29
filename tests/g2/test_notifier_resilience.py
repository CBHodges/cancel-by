"""T_RECOVER (resilience): partial runs reopen the day, interrupted runs resume, stale workers stand down."""

import json

import pytest

from cancelby_notifier.gmail import LocalSimulatedGmail
from notifier_support import OWNER, Harness, day, et, item, projection

RUN_KEY = "morning-check:2027-01-09"


def _fixed(proj):
    return lambda logical_day: proj


class _FailsFor(LocalSimulatedGmail):
    """Sends normally except for one item, whose send drops the connection before anything is sent."""

    def __init__(self, path, owner, item_id):
        super().__init__(path, owner)
        self.item_id = item_id

    def send(self, **kwargs):
        if f":{self.item_id}:" in kwargs["delivery_key"]:
            raise ConnectionError("gmail unreachable")
        return super().send(**kwargs)


class _Crash(BaseException):
    """The worker process dies mid-delivery (nothing below the runner can catch it)."""


class _Crashing(LocalSimulatedGmail):
    def send(self, **kwargs):
        raise _Crash()


def test_unknown_delivery_leaves_run_partial_and_same_day_retry_finishes(tmp_path):
    h = Harness(tmp_path)
    h.items = [item("A-1"), item("B-2")]
    first = h.run(et(2027, 1, 9), gmail=_FailsFor(tmp_path / "outbox.json", OWNER, "B-2"))
    assert first["status"] == "partial" and [m["status"] for m in first["gmail_deliveries"]] == ["sent", "unknown"]
    assert h.store.completed_runs(day("2027-01-09")) == 0
    second = h.run(et(2027, 1, 9, 9))
    assert second["status"] == "completed" and second["takeover"] is True
    assert [m["status"] for m in second["gmail_deliveries"]] == ["duplicate_suppressed", "sent"]
    assert len(h.gmail.messages()) == 2  # A-1 never resent, B-2 delivered once
    assert h.run(et(2027, 1, 9, 10))["status"] == "duplicate"


def test_interrupted_run_takeover_reaccepts_its_own_projection(tmp_path):
    h = Harness(tmp_path)
    proj = projection([item()], "2027-01-09", job="PROJ-20270109-R1")
    with pytest.raises(_Crash):
        h.run(et(2027, 1, 9), fetch_projection=_fixed(proj), gmail=_Crashing(tmp_path / "outbox.json", OWNER))
    assert h.gmail.messages() == []
    resumed = h.run(et(2027, 1, 9, 8, 40), fetch_projection=_fixed(proj))
    assert resumed["status"] == "completed" and resumed["takeover"] is True and len(h.gmail.messages()) == 1
    replay = projection([item()], "2027-01-10", job="PROJ-20270109-R1")
    other_run = h.run(et(2027, 1, 10), fetch_projection=_fixed(replay))
    assert other_run["status"] == "failed" and other_run["reason"] == "duplicate_job"


def test_stale_worker_stops_after_lease_takeover(tmp_path):
    h = Harness(tmp_path)
    taken_over = {}

    def stalled_fetch(logical_day):
        taken_over["record"] = h.run(et(2027, 1, 9, 9))  # a second worker takes the expired lease meanwhile
        return projection([item(), item("LATE-ITEM-01")], "2027-01-09", job="STALE-WORKER")

    stale = h.run(et(2027, 1, 9), fetch_projection=stalled_fetch)
    assert taken_over["record"]["status"] == "completed" and taken_over["record"]["takeover"] is True
    assert stale["status"] == "superseded" and stale["messages_sent"] == 0
    assert len(h.gmail.messages()) == 1 and not any("LATE-ITEM-01" in m["subject"] for m in h.gmail.messages())
    run = next(r for r in h.store.runs() if r["run_key"] == RUN_KEY)
    assert run["status"] == "completed" and run["attempts"] == 2
    log = json.loads((tmp_path / "box" / "reminder-log" / "morning-check-2027-01-09.json").read_text())
    assert log["status"] == "completed"


def test_finish_run_only_for_current_attempt(tmp_path):
    h = Harness(tmp_path)
    assert h.store.acquire_run_owned(RUN_KEY, day("2027-01-09"), "schedule", et(2027, 1, 9)) == ("acquired", 1)
    assert h.store.acquire_run_owned(RUN_KEY, day("2027-01-09"), "schedule", et(2027, 1, 9, 9)) == ("takeover", 2)
    assert h.store.owns_run(RUN_KEY, 1) is False and h.store.owns_run(RUN_KEY, 2) is True
    assert h.store.finish_run(RUN_KEY, "completed", "x", {}, attempt=1) is False
    assert h.store.runs()[0]["status"] == "running"
    assert h.store.finish_run(RUN_KEY, "completed", "x", {}, attempt=2) is True
