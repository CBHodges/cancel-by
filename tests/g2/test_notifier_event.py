"""T_EVENT: one stable demo-calendar event per item, reconciled by key, updated or deactivated in place."""

from cancelby_notifier.calendar_events import LocalSimulatedCalendar
from notifier_support import Harness, et, item


def _retry_same_day(h):
    h.store.finish_run("morning-check:2027-01-09", "failed", "x", {})


def test_replay_creates_one_event(tmp_path):
    h = Harness(tmp_path)
    h.run(et(2027, 1, 9))
    h.run(et(2027, 1, 10))
    h.run(et(2027, 1, 11))
    events = h.calendar.events()
    assert len(events) == 1 and events[0]["event_key"] == "cancelby-EMBER-DAYS-05"


def test_event_has_no_attendees_or_invites(tmp_path):
    h = Harness(tmp_path)
    h.run(et(2027, 1, 9))
    event = h.calendar.events()[0]
    assert event["attendees"] == [] and event["simulated"] is True and event["date"] == "2027-01-16"


class _Interrupted(LocalSimulatedCalendar):
    """Creates the event remotely, then loses the response."""

    def create(self, **kwargs):
        super().create(**kwargs)
        raise TimeoutError("response lost after remote creation")


def test_interruption_after_remote_creation_reconciled_by_key(tmp_path):
    h = Harness(tmp_path)
    first = h.run(et(2027, 1, 9), calendar=_Interrupted(tmp_path / "calendar.json", "demo-cal"))
    assert first["calendar_deliveries"][0]["status"] == "unknown"
    _retry_same_day(h)
    second = h.run(et(2027, 1, 9, 9))
    assert second["calendar_deliveries"][0]["action"] == "unchanged"
    assert len(h.calendar.events()) == 1
    assert h.store.calendar_event("EMBER-DAYS-05")["event_id"] == h.calendar.events()[0]["id"]


def test_revised_date_updates_in_place(tmp_path):
    h = Harness(tmp_path)
    h.run(et(2027, 1, 9))
    h.items = [item(deadline="2027-01-14")]
    h.rev = 2
    record = h.run(et(2027, 1, 10))
    events = h.calendar.events()
    assert record["events_updated"] == 1 and len(events) == 1 and events[0]["date"] == "2027-01-14"


def test_keep_deactivates_without_deleting(tmp_path):
    h = Harness(tmp_path)
    h.run(et(2027, 1, 9))
    h.items = [item(decision="keep")]
    record = h.run(et(2027, 1, 10))
    events = h.calendar.events()
    assert record["events_deactivated"] == 1
    assert len(events) == 1 and events[0]["active"] is False and events[0]["title"].startswith("[inactive]")


def test_stale_operation_deactivates(tmp_path):
    h = Harness(tmp_path)
    h.run(et(2027, 1, 9))
    h.items = [item(operation="deactivate")]
    assert h.run(et(2027, 1, 10))["events_deactivated"] == 1


def test_reactivation_after_keep_reversed(tmp_path):
    h = Harness(tmp_path)
    h.run(et(2027, 1, 9))
    h.items = [item(decision="keep")]
    h.run(et(2027, 1, 10))
    h.items = [item(decision="plan_to_cancel")]
    record = h.run(et(2027, 1, 11))
    assert record["events_updated"] == 1 and h.calendar.events()[0]["active"] is True


def test_unrelated_events_untouched(tmp_path):
    h = Harness(tmp_path)
    other = h.calendar.create(event_key="someone-else", title="Dentist", date="2027-01-12", description="")
    before = [e for e in h.calendar.events() if e["id"] == other]
    h.run(et(2027, 1, 9))
    h.items = [item(decision="keep")]
    h.run(et(2027, 1, 10))
    after = [e for e in h.calendar.events() if e["id"] == other]
    assert before == after and len(h.calendar.events()) == 2


def test_keep_without_event_is_absent_noop(tmp_path):
    h = Harness(tmp_path)
    h.items = [item(decision="keep")]
    record = h.run(et(2027, 1, 9))
    assert record["calendar_deliveries"][0]["action"] == "absent" and h.calendar.events() == []


def test_calendar_flag_off_records_disabled(tmp_path):
    h = Harness(tmp_path, calendar=False)
    record = h.run(et(2027, 1, 9))
    assert record["status"] == "completed" and h.calendar.events() == []
    assert record["calendar_deliveries"][0]["error"] == "disabled"


def test_missing_calendar_id_records_not_connected(tmp_path):
    h = Harness(tmp_path, calendar_id=None)
    record = h.run(et(2027, 1, 9))
    assert record["calendar_deliveries"][0]["error"] == "not_connected"


def test_events_outside_mail_window_still_get_one_event(tmp_path):
    h = Harness(tmp_path)
    h.items = [item(deadline="2027-03-01")]
    record = h.run(et(2027, 1, 9))
    assert record["messages_sent"] == 0 and record["events_created"] == 1
