"""RFC 5545 VCALENDAR/VEVENT builder: all-day cancel-by events with 3-day and 1-day display alarms."""

from datetime import datetime, timedelta, timezone

from .ics_text import escape_text, serialize

PRODID = "-//Cancel-By//Cancel-By Deadlines 1.0//EN"
CALENDAR_NAME = "Cancel-By deadlines"
UID_DOMAIN = "cancelby.local"
ALARMS = (("-P3D", "in 3 days"), ("-P1D", "tomorrow"))


def uid(item_id):
    """Stable, deterministic event UID so calendar clients update rather than duplicate events."""
    return f"cancelby-{item_id}@{UID_DOMAIN}"


def summary(entry):
    """Event title."""
    return f"Cancel-By: {entry['company']}"


def description(entry):
    """Plain-text event body: the deadline, renewal date and the exact verified proof quotes."""
    lines = [f"Cancel by {entry['date'].isoformat()} to stop {entry['company']} from renewing.",
             f"Renewal date: {entry['renewal_date'] or 'not stated in the document'}",
             f"Decision: {entry['decision_label']}"]
    if entry["quotes"]:
        lines.append("Verified contract proof (exact quotes):")
        lines += [f"“{quote}”" for quote in entry["quotes"]]
    if entry.get("source"):
        lines.append(f"Source document: {entry['source']}")
    lines.append(f"Cancel-By item: {entry['item_id']}")
    return "\n".join(lines)


def _stamp(entry, fallback):
    raw = entry.get("updated_at")
    try:
        moment = datetime.fromisoformat(raw.replace("Z", "+00:00")) if raw else fallback
    except ValueError:
        moment = fallback
    return moment.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _alarm(trigger, entry, when):
    return ["BEGIN:VALARM", "ACTION:DISPLAY", f"TRIGGER:{trigger}",
            f"DESCRIPTION:{escape_text(f'{summary(entry)} - cancel-by deadline {when}')}", "END:VALARM"]


def vevent(entry, now):
    """Content lines for one all-day event (DTEND is the exclusive next day)."""
    start = entry["date"]
    lines = ["BEGIN:VEVENT", f"UID:{uid(entry['item_id'])}", f"DTSTAMP:{_stamp(entry, now)}",
             f"DTSTART;VALUE=DATE:{start.strftime('%Y%m%d')}",
             f"DTEND;VALUE=DATE:{(start + timedelta(days=1)).strftime('%Y%m%d')}",
             f"SUMMARY:{escape_text(summary(entry))}", f"DESCRIPTION:{escape_text(description(entry))}",
             "TRANSP:TRANSPARENT", "STATUS:CONFIRMED", "CATEGORIES:Cancel-By"]
    for trigger, when in ALARMS:
        lines += _alarm(trigger, entry, when)
    return lines + ["END:VEVENT"]


def calendar(entries, now=None):
    """A complete VCALENDAR document (str, CRLF line endings) holding one event per entry."""
    now = now or datetime.now(timezone.utc)
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", f"PRODID:{PRODID}", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
             f"X-WR-CALNAME:{escape_text(CALENDAR_NAME)}", "REFRESH-INTERVAL;VALUE=DURATION:PT6H",
             "X-PUBLISHED-TTL:PT6H"]
    for entry in entries:
        lines += vevent(entry, now)
    return serialize(lines + ["END:VCALENDAR"])
