"""Test helpers for the notifier: contract-valid projections, an Eastern clock and a wired harness."""

import hashlib
from datetime import date, datetime

from cancelby_notifier.box_log import LocalBoxLog
from cancelby_notifier.calendar_events import LocalSimulatedCalendar
from cancelby_notifier.clock import EASTERN
from cancelby_notifier.gmail import LocalSimulatedGmail
from cancelby_notifier.runner import run_morning_check
from cancelby_notifier.settings import NotifierSettings
from cancelby_notifier.store import NotifierStore
from g2_support import CONTRACTS

OWNER = "owner-demo@example.invalid"


def et(year, month, day, hour=8, minute=0):
    """Aware America/New_York timestamp."""
    return datetime(year, month, day, hour, minute, tzinfo=EASTERN)


def item(item_id="EMBER-DAYS-05", deadline="2027-01-16", decision="not_decided", operation="evaluate"):
    """One reminders-contract item with a deterministic record hash."""
    digest = hashlib.sha256(f"{item_id}|{deadline}|{decision}".encode()).hexdigest()
    return {"item": item_id, "deadline": deadline, "decision": decision, "operation": operation,
            "record_sha256": digest}


def projection(items, day, job=None, rev=1):
    """Contract-valid reminder projection for a logical day."""
    return {"version": "1.0", "job": job or f"MORNING-{day.replace('-', '')}-R{rev}", "logical_day": day,
            "state_revision": rev, "items": items}


class Harness:
    """Store, simulated adapters and a queue of projections keyed by logical day."""

    def __init__(self, tmp_path, gmail=True, calendar=True, owner=OWNER, calendar_id="demo-cal"):
        self.settings = NotifierSettings(data_dir=tmp_path, contracts_dir=CONTRACTS, owner_demo_email=owner,
                                         calendar_id=calendar_id, feature_gmail=gmail, feature_calendar=calendar,
                                         dashboard_url="https://cancelby.example.invalid/")
        self.store = NotifierStore(tmp_path / "notifier.sqlite3")
        self.gmail = LocalSimulatedGmail(tmp_path / "outbox.json", owner)
        self.calendar = LocalSimulatedCalendar(tmp_path / "calendar.json", calendar_id)
        self.box_log = LocalBoxLog(tmp_path / "box" / "reminder-log")
        self.items = [item()]
        self.rev = 1
        self.fetches = []

    def fetch(self, logical_day):
        self.fetches.append(logical_day)
        return projection(self.items, logical_day.isoformat(), job=f"J{len(self.fetches)}-{logical_day:%Y%m%d}",
                          rev=self.rev)

    def run(self, now, trigger="schedule", **overrides):
        kwargs = {"now": now, "trigger": trigger, "settings": self.settings, "store": self.store,
                  "fetch_projection": self.fetch, "gmail": self.gmail, "calendar": self.calendar,
                  "box_log": self.box_log}
        kwargs.update(overrides)
        return run_morning_check(**kwargs)


def day(text):
    """date from ISO text."""
    return date.fromisoformat(text)
