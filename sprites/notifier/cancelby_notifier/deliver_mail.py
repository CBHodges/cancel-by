"""Gmail delivery step: owner-only, one message per (Eastern date, item), ambiguous sends reconciled."""

from .eligibility import days_remaining, mail_eligible
from .errors import NotConnectedError, RecipientNotAllowedError
from .gmail import compose


def mail_channel_state(settings, gmail):
    """None when Gmail may send; otherwise the recorded reason (disabled or not_connected)."""
    if not settings.feature_gmail:
        return "disabled"
    if gmail is None or not settings.owner_demo_email:
        return "not_connected"
    return None


def _record(ctx, item, status, message_id=None, error=None):
    record = {"delivery_key": f"{ctx['day']}:{item}:gmail", "run_key": ctx["run_key"],
              "eastern_date": ctx["day"], "item": item, "recipient": ctx["settings"].owner_demo_email,
              "status": status, "message_id": message_id, "error": error, "updated_at": ctx["now"]}
    ctx["store"].put_gmail_delivery(record)
    return record


def _reconcile(ctx, item, key):
    """An earlier ambiguous send must be found (or proven absent) before any retry."""
    try:
        found = ctx["gmail"].find_sent(key)
    except Exception as exc:  # noqa: BLE001 - reconciliation failure keeps the outcome unknown
        return _record(ctx, item, "unknown", error=f"reconcile_failed:{type(exc).__name__}")
    if found:
        return _record(ctx, item, "sent", message_id=found, error="reconciled")
    return None


def _send(ctx, entry):
    item = entry["item"]
    settings = ctx["settings"]
    subject, body = compose(item, entry["deadline"], days_remaining(entry["deadline"], ctx["logical_day"]),
                            settings.dashboard_url)
    try:
        message_id = ctx["gmail"].send(to=settings.owner_demo_email, subject=subject, body=body,
                                       delivery_key=f"{ctx['day']}:{item}:gmail")
    except RecipientNotAllowedError as exc:
        return _record(ctx, item, "failed", error=f"recipient_rejected:{type(exc).__name__}")
    except NotConnectedError:
        return _record(ctx, item, "skipped", error="not_connected")
    except Exception as exc:  # noqa: BLE001 - outcome unknown: never blindly resend
        return _record(ctx, item, "unknown", error=f"ambiguous:{type(exc).__name__}")
    return _record(ctx, item, "sent", message_id=message_id)


def _deliver_one(ctx, entry, state):
    key = f"{ctx['day']}:{entry['item']}:gmail"
    existing = ctx["store"].gmail_delivery(key)
    if existing and existing["status"] == "sent":
        return dict(existing, status="duplicate_suppressed")
    if state:
        return _record(ctx, entry["item"], "skipped", error=state)
    ctx["guard"]()  # a superseded worker must not touch Gmail
    if existing and existing["status"] == "unknown":
        reconciled = _reconcile(ctx, entry["item"], key)
        if reconciled is not None:
            return reconciled
    return _send(ctx, entry)


def deliver_mail(items, *, logical_day, run_key, settings, store, gmail, now_iso, guard=None):
    """Deliver due reminders; returns one result per eligible item. guard() raises once the run is lost."""
    ctx = {"day": logical_day.isoformat(), "logical_day": logical_day, "run_key": run_key,
           "settings": settings, "store": store, "gmail": gmail, "now": now_iso, "guard": guard or (lambda: None)}
    state = mail_channel_state(settings, gmail)
    return [_deliver_one(ctx, entry, state) for entry in items if mail_eligible(entry, logical_day)]
