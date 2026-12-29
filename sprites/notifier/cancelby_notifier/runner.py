"""Morning check runner: lock the run key, validate the projection, deliver, log to Box and report."""

import time
from datetime import timedelta, timezone

from .clock import logical_day_for, require_aware, utc_iso
from .deliver_calendar import deliver_calendar
from .deliver_mail import deliver_mail
from .eligibility import days_remaining, mail_eligible
from .errors import NotConnectedError, ProjectionRejectedError, RunSupersededError
from .projection import load_validator, validate_projection
from .recovery import flush_pending_logs, record_missed_days, resolve_trigger, run_key_for, write_box_log


def _base_record(run_key, logical_day, trigger, now_iso):
    return {"run_key": run_key, "logical_date": logical_day.isoformat(), "trigger": trigger,
            "started_at": now_iso, "finished_at": now_iso, "status": "running", "reason": None,
            "missed_run_detected": False, "missed_days": [], "reminders": [], "gmail_deliveries": [],
            "calendar_deliveries": [], "messages_sent": 0, "events_created": 0, "events_updated": 0,
            "events_deactivated": 0, "box_log": None, "log_recovered": 0, "slept": False}


def _fetch(fetch_projection, logical_day, settings, store, run_key):
    try:
        projection = fetch_projection(logical_day)
    except ProjectionRejectedError:
        raise
    except NotConnectedError as exc:
        raise ProjectionRejectedError("core_not_connected") from exc
    except Exception as exc:  # noqa: BLE001 - fail closed on any fetch problem
        raise ProjectionRejectedError(f"fetch_failed:{type(exc).__name__}") from exc
    return validate_projection(projection, logical_day=logical_day,
                               validator=load_validator(settings.contracts_dir), store=store, run_key=run_key)


def _reminder_view(items, logical_day):
    return [{"item_id": i["item"], "deadline": i["deadline"], "decision": i["decision"],
             "operation": i["operation"], "days_remaining": days_remaining(i["deadline"], logical_day),
             "mail_eligible": mail_eligible(i, logical_day)} for i in items]


def _guard(ctx, run_key):
    """Raise RunSupersededError once another attempt has taken this run over."""
    def check():
        if not ctx["store"].owns_run(run_key, ctx["attempt"]):
            raise RunSupersededError(run_key)
    return check


def _incomplete(record):
    """True when an enabled delivery failed or has an unknown outcome (disabled/not_connected skips excluded)."""
    return (any(m["status"] in {"failed", "unknown"} for m in record["gmail_deliveries"])
            or any(c["status"] in {"failed", "unknown"} for c in record["calendar_deliveries"]))


def _deliver(record, projection, ctx):
    items = projection["items"]
    day = ctx["logical_day"]
    record["reminders"] = _reminder_view(items, day)
    common = {"logical_day": day, "run_key": record["run_key"], "settings": ctx["settings"],
              "store": ctx["store"], "now_iso": ctx["now_iso"], "guard": _guard(ctx, record["run_key"])}
    mail = deliver_mail(items, gmail=ctx["gmail"], **common)
    cal = deliver_calendar(items, calendar=ctx["calendar"], **common)
    record["gmail_deliveries"] = [{"item_id": m["item"], "recipient_locked_owner": True,
                                   "status": m["status"], "error": m["error"]} for m in mail]
    record["calendar_deliveries"] = [{"item_id": c["item"], "event_key": c["event_key"], "action": c["action"],
                                      "status": c["status"], "error": c["error"]} for c in cal]
    record["messages_sent"] = sum(1 for m in mail if m["status"] == "sent" and m.get("error") != "reconciled")
    for action, field in (("created", "events_created"), ("updated", "events_updated"),
                          ("deactivated", "events_deactivated")):
        record[field] = sum(1 for c in cal if c["action"] == action and c["status"] == "ok")


def _execute(record, ctx):
    try:
        projection = _fetch(ctx["fetch_projection"], ctx["logical_day"], ctx["settings"], ctx["store"],
                            record["run_key"])
    except ProjectionRejectedError as exc:
        record.update(status="failed", reason=exc.reason)
        return
    ctx["store"].record_projection(projection["job"], projection["state_revision"],
                                   projection["logical_day"], ctx["now_iso"], record["run_key"])
    try:
        _deliver(record, projection, ctx)
    except RunSupersededError:
        record.update(status="superseded", reason="lease_lost")
        return
    # A failed or unknown delivery leaves the day open so a later same-day run can reconcile it.
    record["status"] = "partial" if _incomplete(record) else "completed"


def _finish(record, ctx):
    store = ctx["store"]
    owned = store.finish_run(record["run_key"], record["status"], record["finished_at"],
                             {k: record[k] for k in ("messages_sent", "events_created", "events_updated",
                                                     "events_deactivated", "missed_days", "reason")},
                             attempt=ctx["attempt"])
    if not owned:  # a newer attempt owns the run: never overwrite its history, Box log or report
        record.update(status="superseded", reason="lease_lost")
        return
    log = {k: record[k] for k in ("run_key", "logical_date", "trigger", "started_at", "finished_at", "status",
                                  "reminders", "gmail_deliveries", "calendar_deliveries")}
    record["box_log"] = write_box_log(store, ctx["box_log"], record["run_key"], log, ctx["now_iso"])
    if ctx["report"] is not None:
        try:
            ctx["report"]({k: record[k] for k in ("run_key", "logical_date", "status", "trigger", "finished_at")})
        except Exception:  # noqa: BLE001 - reporting never undoes a completed run
            record["report_error"] = True


def _elapsed_clock(now):
    """Default clock: `now` plus real elapsed monotonic time (wall-clock in production, never before `now`)."""
    began = time.monotonic()
    return lambda: now + timedelta(seconds=time.monotonic() - began)


def _completed_at(clock, now):
    """Real completion instant (UTC text, whole seconds) from the injectable clock; never before `now`."""
    done = require_aware(clock()).astimezone(timezone.utc).replace(microsecond=0)
    return utc_iso(max(done, now))


def run_morning_check(*, now, trigger, settings, store, fetch_projection, gmail, calendar, box_log,
                      report=None, sleeper=None, woken_by_schedule=False, clock=None):
    """Run (or safely skip) the morning check for the logical Eastern day containing `now`.

    `now` fixes the logical day and start time; `clock` (default: `now` plus real elapsed time) stamps the
    real finish time.
    """
    now = require_aware(now).astimezone(timezone.utc)
    clock = clock or _elapsed_clock(now)
    logical_day = logical_day_for(now)
    run_key, now_iso = run_key_for(logical_day), utc_iso(now)
    record = _base_record(run_key, logical_day, resolve_trigger(trigger, now, logical_day), now_iso)
    record["log_recovered"] = flush_pending_logs(store, box_log)
    lock, attempt = store.acquire_run_owned(run_key, logical_day, record["trigger"], now)
    if lock in {"duplicate", "locked"}:
        record["status"] = lock
        record["finished_at"] = _completed_at(clock, now)
    else:
        record["takeover"] = lock == "takeover"
        record["missed_days"] = record_missed_days(store, logical_day, now_iso)
        record["missed_run_detected"] = bool(record["missed_days"]) or record["trigger"] == "catch_up"
        ctx = {"logical_day": logical_day, "now_iso": now_iso, "settings": settings, "store": store,
               "fetch_projection": fetch_projection, "gmail": gmail, "calendar": calendar,
               "box_log": box_log, "report": report, "attempt": attempt}
        _execute(record, ctx)
        record["finished_at"] = _completed_at(clock, now)
        _finish(record, ctx)
    if woken_by_schedule and sleeper is not None:
        sleeper()
        record["slept"] = True
    return record
