"""Calendar delivery step: one stable event per item, reconciled by key, updated or deactivated in place."""

from .eligibility import is_active


def calendar_channel_state(settings, calendar):
    """None when Calendar may write; otherwise the recorded reason (disabled or not_connected)."""
    if not settings.feature_calendar:
        return "disabled"
    if calendar is None or not settings.calendar_id:
        return "not_connected"
    return None


def event_key_for(item):
    """Stable private event key for an item."""
    return f"cancelby-{item}"


def _locate(ctx, item, key):
    """Stored event or, after an interrupted create, the remote event found by key."""
    stored = ctx["store"].calendar_event(item)
    if stored:
        return stored["event_id"], stored["event_date"], bool(stored["active"])
    remote = ctx["calendar"].find(key)
    if remote:
        return remote["id"], remote.get("date"), remote.get("active", True)
    return None, None, False


def _save_event(ctx, item, key, event_id, event_date, active):
    ctx["store"].put_calendar_event({"item": item, "event_key": key, "event_id": event_id,
                                     "event_date": event_date, "active": int(active), "updated_at": ctx["now"]})


def _active_details(ctx, item, deadline):
    """Title and description of a live deadline event (identical on create and on every update)."""
    return {"title": f"Cancel-By deadline: {item}",
            "description": f"Cancel by {deadline}. Review: {ctx['dashboard']}"}


def _sync_active(ctx, entry, key):
    item, deadline = entry["item"], entry["deadline"]
    event_id, event_date, active = _locate(ctx, item, key)
    if event_id is None:
        event_id = ctx["calendar"].create(event_key=key, date=deadline, **_active_details(ctx, item, deadline))
        action = "created"
    elif event_date != deadline or not active:
        ctx["calendar"].update(event_id, date=deadline, active=True, **_active_details(ctx, item, deadline))
        action = "updated"
    else:
        action = "unchanged"
    _save_event(ctx, item, key, event_id, deadline, True)
    return action


def _deactivate(ctx, entry, key):
    event_id, event_date, active = _locate(ctx, entry["item"], key)
    if event_id is None:
        return "absent"
    if active:
        ctx["calendar"].update(event_id, active=False, title=f"[inactive] Cancel-By: {entry['item']}")
    _save_event(ctx, entry["item"], key, event_id, event_date or entry["deadline"], False)
    return "deactivated" if active else "unchanged"


def _deliver_one(ctx, entry, state):
    key = event_key_for(entry["item"])
    status, error, action = "ok", None, "none"
    if state:
        status, error = "skipped", state
    else:
        ctx["guard"]()  # a superseded worker must not touch the calendar
        try:
            action = _sync_active(ctx, entry, key) if is_active(entry) else _deactivate(ctx, entry, key)
        except Exception as exc:  # noqa: BLE001 - next run reconciles by stable key
            status, error = "unknown", f"ambiguous:{type(exc).__name__}"
    record = {"eastern_date": ctx["day"], "item": entry["item"], "run_key": ctx["run_key"], "event_key": key,
              "action": action, "status": status, "error": error, "updated_at": ctx["now"]}
    ctx["store"].put_calendar_delivery(record)
    return record


def deliver_calendar(items, *, logical_day, run_key, settings, store, calendar, now_iso, guard=None):
    """Synchronise the demo calendar with every projected item; returns one record per item."""
    ctx = {"day": logical_day.isoformat(), "run_key": run_key, "store": store, "calendar": calendar,
           "now": now_iso, "dashboard": settings.dashboard_url, "guard": guard or (lambda: None)}
    state = calendar_channel_state(settings, calendar)
    return [_deliver_one(ctx, entry, state) for entry in items]
