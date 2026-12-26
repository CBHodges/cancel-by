"""Reminder eligibility: days remaining, active items and the 0-7 day / overdue Gmail window."""

from datetime import date

MAIL_WINDOW_DAYS = 7


def days_remaining(deadline, logical_day):
    """Whole calendar days from the logical Eastern day to the deadline (negative when overdue)."""
    return (date.fromisoformat(deadline) - logical_day).days


def is_active(item):
    """An item stays active only for evaluate operations whose decision is not Keep."""
    return item["operation"] == "evaluate" and item["decision"] != "keep"


def mail_eligible(item, logical_day):
    """Gmail is due for active items whose deadline is 0-7 days away or already overdue."""
    return is_active(item) and days_remaining(item["deadline"], logical_day) <= MAIL_WINDOW_DAYS
