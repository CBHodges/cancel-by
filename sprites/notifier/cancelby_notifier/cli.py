"""Command line entry for the Sprites 2 automation: wire settings, adapters and run the morning check."""

import argparse
import json
import os
import sys
from datetime import datetime, timezone

from .box_log import LocalBoxLog, SpritesBoxLogConnector
from .calendar_events import LocalSimulatedCalendar, SpritesCalendarConnector
from .core_client import CoreProjectionClient
from .gmail import LocalSimulatedGmail, SpritesGmailConnector
from .runner import run_morning_check
from .settings import from_env
from .store import NotifierStore


def build_adapters(settings, mode):
    """Simulated local adapters in local mode; live Sprites connectors otherwise."""
    data = settings.data_dir
    if mode == "local":
        return (LocalSimulatedGmail(data / "gmail-outbox.json", settings.owner_demo_email),
                LocalSimulatedCalendar(data / "calendar.json", settings.calendar_id or "local-demo-calendar"),
                LocalBoxLog(data / "box" / "reminder-log"))
    return (SpritesGmailConnector(settings.owner_demo_email),
            SpritesCalendarConnector(settings.calendar_id),
            SpritesBoxLogConnector())


def parse_now(text):
    """Aware timestamp from ISO 8601 text, or the current UTC time."""
    if not text:
        return datetime.now(timezone.utc)
    value = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if value.tzinfo is None:
        raise SystemExit("--now must include a UTC offset")
    return value


def main(argv=None):
    """Parse arguments, run once and print a JSON summary (never prints credentials)."""
    parser = argparse.ArgumentParser(prog="cancelby_notifier")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="run the morning check once")
    run.add_argument("--trigger", default="schedule", choices=["schedule", "catch_up", "manual_demo"])
    run.add_argument("--now", default=None)
    run.add_argument("--woken-by-schedule", action="store_true")
    args = parser.parse_args(argv)
    settings = from_env()
    gmail, calendar, box_log = build_adapters(settings, os.environ.get("CANCELBY_MODE", "live"))
    core = CoreProjectionClient()
    record = run_morning_check(now=parse_now(args.now), trigger=args.trigger, settings=settings,
                               store=NotifierStore(settings.data_dir / "notifier.sqlite3"),
                               fetch_projection=core.fetch_projection, gmail=gmail, calendar=calendar,
                               box_log=box_log, report=core.report, woken_by_schedule=args.woken_by_schedule)
    json.dump({k: record[k] for k in ("run_key", "trigger", "status", "reason", "messages_sent",
                                      "events_created", "events_updated", "events_deactivated", "box_log")},
              sys.stdout, sort_keys=True)
    sys.stdout.write("\n")
    return 0 if record["status"] in {"completed", "duplicate"} else 1
