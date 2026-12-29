"""Codex review hardening: real run completion time and full calendar metadata restore on reactivation."""

import json
from datetime import timedelta

import httpx

from cancelby_notifier.calendar_events import SpritesCalendarConnector
from notifier_support import Harness, et, item


def test_L02_finished_at_records_real_completion_time(tmp_path):
    h = Harness(tmp_path)
    start = et(2027, 1, 9)
    reports = []
    record = h.run(start, report=reports.append, clock=lambda: start + timedelta(seconds=42))
    assert record["started_at"] == "2027-01-09T13:00:00+00:00"
    assert record["finished_at"] == reports[0]["finished_at"] == "2027-01-09T13:00:42+00:00"
    log = json.loads((tmp_path / "box" / "reminder-log" / "morning-check-2027-01-09.json").read_text())
    assert log["finished_at"] == "2027-01-09T13:00:42+00:00"
    again = h.run(start + timedelta(minutes=1), clock=lambda: start + timedelta(minutes=1, seconds=3))
    assert again["status"] == "duplicate" and again["finished_at"] == "2027-01-09T13:01:03+00:00"
    early = h.run(start + timedelta(minutes=2), clock=lambda: start)
    assert early["finished_at"] == early["started_at"]


def test_P2_reactivated_and_moved_event_restores_title_description_and_opacity(tmp_path):
    h = Harness(tmp_path)
    h.run(et(2027, 1, 9))
    created = dict(h.calendar.events()[0])
    h.items = [item(decision="keep")]
    h.run(et(2027, 1, 10))
    assert h.calendar.events()[0]["title"].startswith("[inactive]")
    h.items = [item(decision="plan_to_cancel", deadline="2027-01-20")]
    h.run(et(2027, 1, 11))
    event = h.calendar.events()[0]
    assert event["active"] is True and event["date"] == "2027-01-20" and event["attendees"] == []
    assert event["title"] == created["title"] == "Cancel-By deadline: EMBER-DAYS-05"
    assert event["description"] == "Cancel by 2027-01-20. Review: https://cancelby.example.invalid/"
    seen = []

    def handler(request):
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={"id": "e1"})

    cal = SpritesCalendarConnector("cal", base_url="https://connector.invalid",
                                   client=httpx.Client(transport=httpx.MockTransport(handler)))
    cal.update("e1", date="2027-01-20", active=True, title="t", description="d")
    cal.update("e1", active=False, title="[inactive] t")
    assert seen[0]["transparency"] == "opaque" and seen[0]["summary"] == "t" and seen[0]["description"] == "d"
    assert seen[1]["transparency"] == "transparent" and seen[0]["sendUpdates"] == seen[1]["sendUpdates"] == "none"
    assert "attendees" not in seen[0]
