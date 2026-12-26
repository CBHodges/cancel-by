"""Run-key recovery: run keys, trigger resolution, missed-day detection and pending Box-log replay."""

from datetime import timedelta

from .clock import is_late

MAX_MISSED_DAYS = 31


def run_key_for(day):
    """Unique run key for one logical Eastern day."""
    return f"morning-check:{day.isoformat()}"


def log_name_for(run_key):
    """Box-safe file name for a run's reminder log."""
    return run_key.replace(":", "-") + ".json"


def resolve_trigger(trigger, now, logical_day):
    """Scheduled runs that start after the 08:00 ET window are recorded as catch-up runs."""
    if trigger not in {"schedule", "catch_up", "manual_demo"}:
        raise ValueError(f"unknown trigger {trigger!r}")
    if trigger == "schedule" and is_late(now, logical_day):
        return "catch_up"
    return trigger


def record_missed_days(store, logical_day, now_iso):
    """Record days between the last completed run and today that never ran; return them."""
    last = store.last_completed_day()
    if last is None or logical_day - last <= timedelta(days=1):
        return []
    first = max(last + timedelta(days=1), logical_day - timedelta(days=MAX_MISSED_DAYS))
    missed, day = [], first
    while day < logical_day:
        store.record_missed(run_key_for(day), day, now_iso)
        missed.append(day.isoformat())
        day += timedelta(days=1)
    return missed


def flush_pending_logs(store, box_log):
    """Retry Box logs that failed earlier; return how many were recovered."""
    if box_log is None:
        return 0
    recovered = 0
    for name, record in store.pending_logs():
        try:
            box_log.write(name, record)
        except Exception:  # noqa: BLE001 - stays pending for the next run
            continue
        store.remove_pending_log(name)
        recovered += 1
    return recovered


def write_box_log(store, box_log, run_key, record, now_iso):
    """Write the run's Box log, keeping it pending on any failure; return written|pending."""
    name = log_name_for(run_key)
    if box_log is not None:
        try:
            box_log.write(name, record)
            return "written"
        except Exception:  # noqa: BLE001 - never lose the record
            pass
    store.add_pending_log(name, record, now_iso)
    return "pending"
