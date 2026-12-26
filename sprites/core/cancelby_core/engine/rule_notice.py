"""Rules 12.2 (calendar days), 12.3 (calendar months), 12.4 (weekdays) and 12.5 (month-end/leap clamps)."""

from datetime import timedelta

from .calendar_math import check_quantity, minus_days, minus_months, weekdays_before
from .outcome import resolved, unresolved

EXCLUDE_ANCHOR = "exclude_anchor_include_result"
WEEKDAY_MODE = "monday_to_friday_holidays_included"


def days_rule(renewal, value, policy):
    """Rule 12.2: renewal minus N calendar days under an explicitly established counting policy."""
    check_quantity(value)
    if policy != EXCLUDE_ANCHOR:
        alt = renewal - timedelta(days=max(value - 1, 0))
        return unresolved("unknown_counting", ("12.2",),
                          "No counting policy is selected from vague notice language.",
                          exclude_anchor_candidate=minus_days(renewal, value).isoformat(),
                          anchor_day_one_candidate=alt.isoformat(), selected_date=None)
    when = minus_days(renewal, value)
    return resolved("calculated", when, ("12.2",),
                    f"Rule 2: {renewal.isoformat()} minus {value} calendar days = {when.isoformat()}; "
                    "the written counting convention excludes the renewal date.",
                    anchor=renewal.isoformat(), notice_days=value, count_policy=policy,
                    notice_value=value, notice_unit="calendar_days")


def months_rule(renewal, value, policy):
    """Rules 12.3/12.5: subtract whole calendar months once; clamp only under a written policy."""
    check_quantity(value)
    if policy is None:
        return unresolved("unknown_month_end_policy", ("12.3",),
                          "Library clamping is a mechanic, not authority to pick contractual policy.",
                          selected_date=None)
    when, clamped = minus_months(renewal, value, policy)
    rules = ("12.3", "12.5") if clamped else ("12.3",)
    return resolved("calculated", when, rules,
                    f"Rule 3: {renewal.isoformat()} minus {value} whole calendar months in one operation"
                    f"{' clamped to the last valid day' if clamped else ''} = {when.isoformat()}.",
                    months=value, clamp_recorded=clamped, month_policy=policy,
                    notice_value=value, notice_unit="calendar_months")


def weekdays_rule(renewal, value, definition, include_anchor=False):
    """Rule 12.4: explicit Monday-Friday counting; weekdays are never a business-day substitute."""
    check_quantity(value)
    if definition != WEEKDAY_MODE:
        return unresolved("unknown_weekday_definition", ("12.4",),
                          "Weekday counting needs a written Monday-Friday definition.")
    when, counted = weekdays_before(renewal, value, include_anchor)
    return resolved("calculated", when, ("12.4",),
                    f"Rule 4 counts {', '.join(d.isoformat() for d in counted)}; deadline {when.isoformat()}.",
                    counted_dates=[d.isoformat() for d in counted], mode="weekday",
                    counted_days_descending=[d.isoformat() for d in counted],
                    notice_value=value, notice_unit="weekdays")


def business_days_rule(value, calendar_days):
    """Business-day notice stays blocked until an applicable complete holiday calendar is supplied."""
    check_quantity(value)
    return unresolved("unknown_business_calendar", ("12.4",),
                      "Business-day calculations are blocked until an applicable complete calendar exists; "
                      "weekdays are not substituted.", no_business_day_result=True,
                      calendar_supplied=bool(calendar_days))


def notice_rule(renewal, notice, terms, include_anchor=False, calendar_days=()):
    """Dispatch a verified notice {value, unit} to its rule."""
    unit, value = notice["unit"], notice["value"]
    if unit == "calendar_days":
        return days_rule(renewal, value, terms.one("counting_policy"))
    if unit == "calendar_months":
        return months_rule(renewal, value, terms.one("month_end_policy"))
    if unit == "weekdays":
        return weekdays_rule(renewal, value, terms.one("weekday_definition"), include_anchor)
    if unit == "business_days":
        return business_days_rule(value, calendar_days)
    return unresolved("invalid_input", (), f"Unsupported notice unit {unit!r}.")
