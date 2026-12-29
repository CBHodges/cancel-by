"""Semantic gate: an exact quote must actually SAY the claimed value for the claimed field."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from . import patterns
from .patterns import MONTHS, NEGATION

EXCLUDE_ANCHOR = "exclude_anchor_include_result"
WEEKDAY_MODE = "monday_to_friday_holidays_included"
CLAMP = "clamp_to_last_valid_day"
FIELDS = tuple(sorted(set(patterns.PATTERNS) - {"auto_renewal_true", "auto_renewal_false"} | {"auto_renewal",
                                                                                               "cadence"}))


class SemanticError(ValueError):
    """The quote exists but does not support the claimed meaning."""

    def __init__(self, code="unsupported_interpretation", detail=""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code


def _cadence(rest):
    rest = rest or ""
    if "month" in rest:
        day = [int(t) for t in rest.replace(";", " ").split() if t.isdigit()]
        return {"unit": "month", "day": day[0] if day else None}
    if "year" in rest:
        return {"unit": "year", "day": None}
    return None


def _auto_renewal(quote):
    if patterns.match("auto_renewal_false", quote):
        return False
    found = patterns.match("auto_renewal_true", quote)
    if found and not NEGATION.search(found.group("rest") or ""):
        return True
    return None


def _offset_delta(offset):
    """timedelta for a written offset: 'UTC+05:00', '+05:00' or 'Z'; out-of-range offsets are rejected."""
    text = offset.removeprefix("UTC")
    if text == "Z":
        return timedelta(0)
    hours, minutes = int(text[1:3]), int(text[4:6])
    if minutes > 59 or hours > 23:
        raise SemanticError("unsupported_interpretation", f"written offset {offset!r} is not a valid UTC offset")
    sign = 1 if text[0] == "+" else -1
    return sign * timedelta(hours=hours, minutes=minutes)


def _check_written_offsets(*texts):
    """Every written numeric offset (inline, zone or parenthesized) must be a valid UTC offset."""
    for text in texts:
        if text and (text[0] in "+-" or text[:4] in ("UTC+", "UTC-")):
            _offset_delta(text)


def _check_offset(iso_date, time_text, zone, offset):
    """A written numeric offset must agree with the written named zone at that wall time."""
    if not (offset and zone and ("/" in zone or zone in ("UTC", "GMT")) and time_text):
        return
    hour, minute = (int(p) for p in time_text.split(":")[:2])
    wall = datetime.fromisoformat(iso_date).replace(hour=hour, minute=minute, tzinfo=ZoneInfo(zone))
    if wall.utcoffset() != _offset_delta(offset):
        raise SemanticError("unsupported_interpretation", "written offset disagrees with written zone")


def parse_when(text):
    """Parse a written cutoff phrase into {date|None, time|None, zone|None}; incomplete dates keep None."""
    found = patterns.WHEN.fullmatch(text)
    if not found:
        raise SemanticError("unsupported_interpretation", "unrecognised cutoff phrase")
    iso = found.group("date") if not found.group("month") else None
    if found.group("month"):
        if not found.group("year"):
            iso = None
        else:
            month = MONTHS.index(found.group("month")) + 1
            iso = date(int(found.group("year")), month, int(found.group("day"))).isoformat()
    inline = found.group("offset_inline")
    _check_written_offsets(inline, found.group("zone"), found.group("offset"))
    zone = found.group("zone") or ("UTC" if inline == "Z" else (f"UTC{inline}" if inline else None))
    time_text = found.group("time")
    if time_text and len(time_text.split(":")[0]) == 1:
        time_text = "0" + time_text
    return {"date": iso, "time": time_text, "zone": zone, "offset": found.group("offset"),
            "written": text, "month_day": None if iso else f"{found.group('month')} {found.group('day')}"}


def _explicit(quote):
    found = patterns.match("explicit_cutoff", quote)
    if not found:
        return None
    value = parse_when(found.group("when"))
    written = patterns.WHEN.fullmatch(found.group("when"))
    inline = written.group("offset_inline") if written and written.group("zone") else None
    value["operator"] = "before" if found.group("op") == "before" else "on_or_before"
    if value["date"]:
        for offset in (value["offset"], inline):
            _check_offset(value["date"], value["time"], value["zone"], offset)
    return value


def _simple(name, quote):
    found = patterns.match(name, quote)
    if not found:
        return None
    return found.group("v") if "v" in found.groupdict() else True


def _cadence_of(quote):
    found = patterns.match("auto_renewal_true", quote)
    return _cadence(found.group("rest")) if found else None


def _notice(quote):
    found = patterns.match("notice", quote)
    return {"value": int(found["n"]), "unit": found["u"].replace(" ", "_")} if found else None


def _document_type(quote):
    value = _simple("document_type", quote)
    return value.lower().replace("-", "_").replace(" ", "_") if value else None


def _amendment(quote):
    found = patterns.match("amendment", quote)
    if not found:
        return None
    return {"replaces": "cancellation_deadline", "date": found["v"], "subscription_id": found["sub"]}


_CONSTANT = {"counting_policy": EXCLUDE_ANCHOR, "weekday_definition": WEEKDAY_MODE, "month_end_policy": CLAMP}
_SPECIAL = {"auto_renewal": _auto_renewal, "cadence": _cadence_of, "explicit_cutoff": _explicit,
            "notice": _notice, "document_type": _document_type, "amendment": _amendment}


def parse_field(name, quote):
    """Value a quote supports for a field, or None when the quote does not carry that meaning."""
    if name not in FIELDS:
        raise SemanticError("unknown_field", name)
    if name in _SPECIAL:
        return _SPECIAL[name](quote)
    if name in _CONSTANT:
        return _CONSTANT[name] if patterns.match(name, quote) else None
    return _simple(name, quote)


def check(name, value, quote):
    """Accept (return the canonical value) only when the quote supports exactly the claimed value."""
    try:
        supported = parse_field(name, quote)
    except (ValueError, KeyError) as exc:
        raise SemanticError("unsupported_interpretation", str(exc)) from exc
    if supported is None:
        raise SemanticError("unsupported_interpretation", f"quote does not state {name}")
    if isinstance(supported, dict):
        claimed = value if isinstance(value, dict) else {}
        keys = [k for k in ("date", "time", "zone", "value", "unit", "replaces") if k in supported]
        if not keys or any(claimed.get(k) != supported[k] for k in keys):
            raise SemanticError("unsupported_interpretation", f"claimed {name} differs from the quote")
        return supported
    if value != supported or isinstance(value, bool) != isinstance(supported, bool):
        raise SemanticError("unsupported_interpretation", f"claimed {name} differs from the quote")
    return supported
