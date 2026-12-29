"""Gregorian calendar arithmetic: typed quantities, day/month/weekday steps and anchored recurrence."""

import calendar
import re
from datetime import date, timedelta

from .outcome import EngineError

MONTH_POLICIES = ("clamp_to_last_valid_day", "same_day_or_clamp")
SUPPORTED_YEARS = (1, 9999)


def check_quantity(value):
    """Notice quantities are bounded nonnegative integers; bool, fractions and negatives are rejected."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0 or value > 100000:
        raise EngineError("invalid_input", f"notice quantity {value!r}")
    return value


def parse_date(text):
    """Strict ISO calendar date (YYYY-MM-DD); invalid written dates such as 2027-02-29 are rejected."""
    if isinstance(text, date):
        return text
    if not isinstance(text, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", text):
        raise EngineError("invalid_input", f"date {text!r}")
    try:
        return date.fromisoformat(text)
    except ValueError as exc:
        raise EngineError("invalid_input", f"date {text!r}") from exc


def is_leap(year):
    """Gregorian leap-year rule (century years only when divisible by 400)."""
    return calendar.isleap(year)


def minus_days(anchor, days):
    """Calendar-day subtraction; leaving the supported year range is arithmetic_overflow."""
    check_quantity(days)
    try:
        return anchor - timedelta(days=days)
    except OverflowError as exc:
        raise EngineError("arithmetic_overflow", "day subtraction left 0001-9999") from exc


def shift_months(anchor, months, policy):
    """Move whole calendar months in ONE operation; return (date, clamped). Unknown policy blocks."""
    if policy not in MONTH_POLICIES:
        raise EngineError("unknown_month_end_policy", f"policy {policy!r}")
    if isinstance(months, bool) or not isinstance(months, int):
        raise EngineError("invalid_input", f"month count {months!r}")
    index = anchor.year * 12 + (anchor.month - 1) + months
    year, month = divmod(index, 12)
    if not SUPPORTED_YEARS[0] <= year <= SUPPORTED_YEARS[1]:
        raise EngineError("arithmetic_overflow", "month shift left 0001-9999")
    last = calendar.monthrange(year, month + 1)[1]
    return date(year, month + 1, min(anchor.day, last)), anchor.day > last


def minus_months(anchor, months, policy):
    """Subtract whole calendar months once (never repeated one-month steps)."""
    check_quantity(months)
    return shift_months(anchor, -months, policy)


def weekdays_before(anchor, count, include_anchor=False):
    """Count Monday-Friday days backward; return (result, counted dates). Holidays are not skipped."""
    check_quantity(count)
    if count == 0:
        return anchor, []
    counted, cursor = [], anchor if include_anchor else minus_days(anchor, 1)
    while len(counted) < count:
        if cursor.weekday() < 5:
            counted.append(cursor)
        if len(counted) < count:
            cursor = minus_days(cursor, 1)
    return counted[-1], counted


def occurrence(anchor, unit, index, policy="clamp_to_last_valid_day"):
    """The index-th recurrence generated directly from the ORIGINAL anchor (no iterative clamping)."""
    months = {"month": 1, "year": 12}.get(unit)
    if months is None:
        raise EngineError("unknown_cadence", f"cadence unit {unit!r}")
    return shift_months(anchor, months * index, policy)[0]


def occurrences(anchor, unit, count, policy="clamp_to_last_valid_day"):
    """First `count` occurrences from the original anchor."""
    return [occurrence(anchor, unit, k, policy) for k in range(count)]


def first_nonpast(anchor, unit, as_of, policy="clamp_to_last_valid_day", limit=12000):
    """Return (next occurrence on/after as_of, past occurrences). Same day is not past."""
    history = []
    for k in range(limit):
        when = occurrence(anchor, unit, k, policy)
        if when >= as_of:
            return when, history
        history.append(when)
    raise EngineError("arithmetic_overflow", "recurrence search exceeded its bound")
