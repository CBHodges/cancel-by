"""America/New_York morning-check clock: logical day, 08:00 schedule instant and lateness window."""

from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

EASTERN = ZoneInfo("America/New_York")
SCHEDULE_TIME = time(8, 0)
SCHEDULE_WINDOW = timedelta(minutes=15)


def require_aware(now):
    """Reject naive datetimes: the scheduler never guesses a host time zone."""
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be a timezone-aware datetime")
    return now


def logical_day_for(now):
    """Eastern date of the morning check that `now` belongs to (before 08:00 ET -> previous day)."""
    local = require_aware(now).astimezone(EASTERN)
    if local.time() >= SCHEDULE_TIME:
        return local.date()
    return local.date() - timedelta(days=1)


def scheduled_instant(day):
    """Aware 08:00 America/New_York instant for a logical day (DST-correct)."""
    return datetime.combine(day, SCHEDULE_TIME, tzinfo=EASTERN)


def is_late(now, day):
    """True when `now` is more than the schedule window after the day's 08:00 ET instant."""
    elapsed = require_aware(now).astimezone(timezone.utc) - scheduled_instant(day).astimezone(timezone.utc)
    return elapsed > SCHEDULE_WINDOW


def utc_iso(now):
    """Canonical UTC ISO 8601 text for a timestamp."""
    return require_aware(now).astimezone(timezone.utc).isoformat()
