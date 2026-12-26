"""Alert preview for the judge demo: what the notifier WOULD deliver; nothing is ever sent from core."""

from datetime import date

MAIL_WINDOW_DAYS = 7


def preview(projection):
    """Per-item preview of the morning check for a projection: email (0-7 days or overdue) and event."""
    logical_day = date.fromisoformat(projection["logical_day"])
    rows = []
    for item in projection["items"]:
        days = (date.fromisoformat(item["deadline"]) - logical_day).days
        active = item["operation"] == "evaluate" and item["decision"] != "keep"
        rows.append({"item": item["item"], "deadline": item["deadline"], "days_remaining": days,
                     "email": active and days <= MAIL_WINDOW_DAYS,
                     "calendar_event": "upsert" if item["operation"] == "evaluate" else "deactivate"})
    return rows


def summary(rows):
    """Counts for the timeline step."""
    return {"emails_previewed": sum(1 for r in rows if r["email"]),
            "events_previewed": sum(1 for r in rows if r["calendar_event"] == "upsert"),
            "events_deactivated": sum(1 for r in rows if r["calendar_event"] == "deactivate")}
