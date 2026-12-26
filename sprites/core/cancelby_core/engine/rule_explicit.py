"""Rules 12.1 (explicit written cutoff) and 12.7 (zone-preserving conversion and display)."""

from datetime import timezone

from . import zones
from .calendar_math import parse_date
from .outcome import EngineError, resolved, unresolved

RULES_DATE_ONLY = ("12.1",)
RULES_INSTANT = ("12.1", "12.7")


def _date_only(cut, when):
    return resolved(
        "explicit", when, RULES_DATE_ONLY,
        "Written date remains explicit; no midnight, end-of-day, or converted prior date is inferred.",
        precision="date_only", cutoff_time=None, utc_instant=None, time_zone=None,
        display_date=when.isoformat(), cutoff_status="unknown",
        boundary_operator=cut.get("operator", "on_or_before"))


def _instant_fields(cut, aware):
    display = zones.to_display(aware)
    fixed = cut["zone"].startswith(("UTC+", "UTC-", "+", "-"))
    return {
        "precision": "instant", "original_time": cut["time"], "original_zone": cut["zone"],
        "cutoff_time": aware.strftime("%H:%M:%S"), "time_zone": cut["zone"],
        "source_iana_zone": None if fixed or aware.tzinfo is timezone.utc else cut["zone"],
        "original": aware.isoformat(), "utc_instant": zones.utc_iso(aware),
        "display_date": display.date().isoformat(), "display_time": display.strftime("%H:%M:%S"),
        "display_time_zone": zones.DISPLAY_ZONE, "local_time": display.isoformat(),
        "boundary_operator": cut.get("operator", "on_or_before"), "inclusive": cut.get("inclusive"),
        "tz_data": zones.zone_data_version(),
    }


def _zone_error(exc, wall):
    extra = {"candidate_utc": getattr(exc, "candidates", []), "no_automatic_fold_choice": True}
    if exc.code == "nonexistent_local_time":
        extra = {"valid_unique_instants": [], "no_forward_shift": True}
    return unresolved(exc.code, RULES_INSTANT, "Local time is not a unique instant; no fold or shift is chosen.",
                      wall_datetime=wall.isoformat(), **extra)


def evaluate(cut):
    """Evaluate one verified explicit cutoff dict {date, time, zone, operator, inclusive}."""
    if not cut.get("date"):
        return unresolved("missing_date_component", RULES_DATE_ONLY,
                          "A written month/day without a year is not completed from as_of.")
    when = parse_date(cut["date"])
    if not cut.get("time"):
        return _date_only(cut, when)
    wall = zones.parse_wall(cut["date"], cut["time"])
    if not cut.get("zone"):
        return unresolved("unknown_zone", RULES_DATE_ONLY, "No source zone or instant is invented.",
                          wall_datetime=wall.isoformat(), utc_instant=None, host_zone_independent=True)
    try:
        aware = zones.localize(wall, zones.resolve_zone(cut["zone"]))
    except EngineError as exc:
        if exc.code in ("nonexistent_local_time", "ambiguous_local_time"):
            return _zone_error(exc, wall)
        raise
    return resolved("explicit", when, RULES_INSTANT,
                    "Explicit written cutoff controls after evidence, applicability and conflict checks; "
                    "the source date is preserved and only the display converts to America/New_York.",
                    **_instant_fields(cut, aware))
