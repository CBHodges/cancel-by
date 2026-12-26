"""Gate G1A Walking Skeleton: push F05 and/or WS01 through Box -> Reader -> Core -> Notifier, locally.

Usage:
    python scripts/walking_skeleton.py --fixture F05 --as-of 2027-01-09
    python scripts/walking_skeleton.py --fixture WS01 --as-of 2027-01-01

Every hop is recorded in the trace with its mode. Box, Gemini, Gmail and Calendar are SIMULATED
locally; the Reader runs as a real separate quarantine process. Exit code 0 only when the gate holds.
"""

import argparse
import json
import sys
import tempfile
from datetime import date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

import ws_stack
from cancelby_core.pipeline import runs  # noqa: E402 - path set by ws_stack
from cancelby_notifier.runner import run_morning_check  # noqa: E402

EXPECTED = {"F05": "2027-01-16", "WS01": "2027-05-31"}


def _morning(as_of):
    return datetime.combine(date.fromisoformat(as_of), time(8, 0), ZoneInfo("America/New_York"))


def _notify(notifier, as_of):
    return run_morning_check(now=_morning(as_of), trigger="schedule", settings=notifier["settings"],
                             store=notifier["store"], fetch_projection=notifier["core"].fetch_projection,
                             gmail=notifier["gmail"], calendar=notifier["calendar"], box_log=notifier["box_log"],
                             report=notifier["core"].report)


def _dashboard(core):
    page = core["client"].get("/")
    items = core["client"].get("/api/items").json()
    details = {row["item"]: core["client"].get(f"/items/{row['item']}").text for row in items["items"]}
    return page.text, items, details


def _hops(core, run_id):
    events = core["agent"].ops.events(run_id)
    return [{"step": e["step"], "status": e["status"], "mode": e["mode"], "file": e["detail"].get("file")}
            for e in events]


def run(fixture_ids, as_of, workdir):
    """Run the skeleton once (core sync + two notifier deliveries) and return the trace."""
    core = ws_stack.build_core(workdir, fixture_ids, as_of)
    run_id = runs.box_sync(core["agent"])
    notifier = ws_stack.build_notifier(workdir, core)
    first, second = _notify(notifier, as_of), _notify(notifier, as_of)
    html, items, details = _dashboard(core)
    rows = {row["company"]: row for row in items["items"]}
    trace = {
        "as_of": as_of, "fixtures": fixture_ids, "hops": _hops(core, run_id), "rows": list(rows.values()),
        "dashboard_shows": {d: f"Cancel by {d}" in html for d in (r["date"] for r in rows.values()) if d},
        "quote_highlighted": all("<mark" in page for page in details.values()),
        "reader_resets": core["agent"].reader.resets, "reader_dirty": any(
            (workdir / "quarantine").iterdir()) if (workdir / "quarantine").exists() else False,
        "notifier_runs": [first["status"], second["status"]],
        "messages": len(notifier["gmail"].messages()), "events": len(notifier["calendar"].events()),
        "message_recipients": sorted({m["to"] for m in notifier["gmail"].messages()}),
        "box_logs": sorted(p.name for p in (workdir / "box-outbox" / "reminder-log").glob("*.json")),
        "last_successful_run": items["status"]["last_successful_run"], "first_run": first,
    }
    core["client"].close()
    core["agent"].db.close()
    return trace


def gate_holds(trace):
    """True when every hop succeeded and each expected cancel-by date is shown with a highlighted quote."""
    dates = {row["date"] for row in trace["rows"]}
    expected = {EXPECTED[f] for f in trace["fixtures"]}
    hops_ok = all(h["status"] in ("ok", "simulated") for h in trace["hops"])
    return (hops_ok and expected <= dates and all(trace["dashboard_shows"].get(d) for d in expected)
            and trace["quote_highlighted"] and not trace["reader_dirty"]
            and trace["reader_resets"] == len(trace["fixtures"]) and trace["notifier_runs"] == ["completed", "duplicate"]
            and trace["last_successful_run"] is not None)


def main(argv=None):
    """CLI entry point; prints a JSON summary of the trace."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--fixture", action="append", choices=sorted(EXPECTED), required=True)
    parser.add_argument("--as-of", required=True)
    args = parser.parse_args(argv)
    with tempfile.TemporaryDirectory(prefix="cancelby-ws-", ignore_cleanup_errors=True) as tmp:
        trace = run(args.fixture, args.as_of, Path(tmp))
    summary = {k: trace[k] for k in ("as_of", "fixtures", "hops", "rows", "dashboard_shows", "quote_highlighted",
                                     "reader_resets", "notifier_runs", "messages", "events", "box_logs")}
    summary["gate"] = "PASS" if gate_holds(trace) else "FAIL"
    print(json.dumps(summary, indent=2))
    return 0 if summary["gate"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
