"""One-click Google Calendar "add event" template links for verified cancel-by deadlines."""

from datetime import timedelta
from urllib.parse import quote, urlencode

from .ics_events import description, summary

BASE = "https://calendar.google.com/calendar/render"
MAX_DETAILS = 1500  # keeps the link well below common URL length limits


def google_calendar_url(entry):
    """https://calendar.google.com/calendar/render?action=TEMPLATE&... for an all-day event."""
    start = entry["date"]
    end = start + timedelta(days=1)  # all-day events use an exclusive end date
    details = description(entry)
    if len(details) > MAX_DETAILS:
        details = details[:MAX_DETAILS - 1] + "…"
    params = {"action": "TEMPLATE", "text": summary(entry),
              "dates": f"{start.strftime('%Y%m%d')}/{end.strftime('%Y%m%d')}", "details": details}
    return f"{BASE}?{urlencode(params, quote_via=quote, safe='/')}"
