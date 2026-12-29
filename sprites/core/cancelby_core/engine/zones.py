"""Time-zone foundations: zone parsing, DST gap/fold validation, UTC and America/New_York display."""

import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

from .outcome import EngineError

DISPLAY_ZONE = "America/New_York"
_OFFSET = re.compile(r"^(?:UTC)?([+-])(\d{2}):(\d{2})$")


def zone_data_version():
    """IANA tz database version in use (tzdata package or system), recorded with calculations."""
    try:
        import tzdata  # noqa: PLC0415 - optional data package
        return f"tzdata {tzdata.IANA_VERSION}"
    except ImportError:
        return "system"


def _offset_value(match, name):
    """Signed timedelta for a matched numeric offset; minutes 0-59 and strictly inside +/-24:00."""
    hours, minutes = int(match.group(2)), int(match.group(3))
    if minutes > 59 or hours > 23:
        raise EngineError("unknown_zone", f"offset {name!r} is not a valid UTC offset")
    sign = 1 if match.group(1) == "+" else -1
    return sign * timedelta(hours=hours, minutes=minutes)


def resolve_zone(name):
    """Map written zone text to tzinfo: UTC, a numeric offset, or an IANA name. Unknown names block."""
    if name is None:
        raise EngineError("unknown_zone", "no source zone was written")
    if name in ("UTC", "Z", "GMT"):
        return timezone.utc
    match = _OFFSET.match(name)
    if match:
        return timezone(_offset_value(match, name))
    if "/" not in name or name not in available_timezones():
        raise EngineError("unknown_zone", f"zone {name!r} is not a known IANA zone")
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise EngineError("unknown_zone", f"zone {name!r}") from exc


def utc_candidates(wall, zone):
    """Distinct UTC instants whose round trip reproduces the wall time (0: gap, 2: fold)."""
    found = []
    for fold in (0, 1):
        aware = wall.replace(tzinfo=zone, fold=fold)
        back = aware.astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None, fold=0)
        instant = aware.astimezone(timezone.utc)
        if back == wall.replace(fold=0) and instant not in found:
            found.append(instant)
    return found


def localize(wall, zone):
    """Attach a zone to a naive wall time, refusing nonexistent and ambiguous local times."""
    if wall.tzinfo is not None:
        raise EngineError("invalid_input", "wall time must be naive")
    found = utc_candidates(wall, zone)
    if not found:
        raise EngineError("nonexistent_local_time", wall.isoformat())
    if len(found) > 1:
        err = EngineError("ambiguous_local_time", wall.isoformat())
        err.candidates = [utc_iso(c) for c in found]
        raise err
    return found[0].astimezone(zone)


def utc_iso(instant):
    """Canonical UTC RFC 3339 text with a Z suffix."""
    if instant.tzinfo is None:
        raise EngineError("invalid_input", "naive datetime has no instant")
    return instant.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def to_display(instant, zone_name=DISPLAY_ZONE):
    """Display an instant in America/New_York without altering the source instant."""
    if instant.tzinfo is None:
        raise EngineError("invalid_input", "naive datetime has no instant")
    return instant.astimezone(ZoneInfo(zone_name))


def parse_wall(date_text, time_text):
    """Combine written ISO date and HH:MM[:SS] into a naive wall datetime."""
    try:
        parts = [int(p) for p in time_text.split(":")]
        hour, minute, second = (parts + [0, 0])[:3]
        return datetime.fromisoformat(date_text).replace(hour=hour, minute=minute, second=second)
    except (ValueError, TypeError) as exc:
        raise EngineError("invalid_input", f"wall time {date_text} {time_text}") from exc
