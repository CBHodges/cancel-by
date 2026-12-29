"""Idempotent demo-calendar adapters: simulated local calendar and the live Sprites Calendar connector.

Events never carry attendees or invitations, and are deactivated in place rather than deleted.
"""

import json
import os
from datetime import date as date_type
from datetime import timedelta
from pathlib import Path

from .connector_http import ConnectorTransport


def _all_day(day):
    """Google all-day start/end pair; the end date is exclusive, so it is the following day."""
    following = (date_type.fromisoformat(day) + timedelta(days=1)).isoformat()
    return {"date": day}, {"date": following}


class LocalSimulatedCalendar:
    """JSON-backed demo calendar; every event is marked simulated."""

    def __init__(self, path, calendar_id="local-demo-calendar"):
        self.path = Path(path)
        self.calendar_id = calendar_id

    def _load(self):
        if not self.path.is_file():
            return []
        return json.loads(self.path.read_text(encoding="utf-8"))

    def _save(self, events):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(events, indent=2), encoding="utf-8")

    def find(self, event_key):
        """Event created earlier with this stable key, or None."""
        return next((dict(e) for e in self._load() if e.get("event_key") == event_key), None)

    def create(self, *, event_key, title, date, description):
        """Create an all-day event with no attendees; return its ID."""
        events = self._load()
        event_id = f"sim-event-{len(events) + 1:05d}"
        events.append({"id": event_id, "event_key": event_key, "title": title, "date": date,
                       "description": description, "attendees": [], "active": True,
                       "calendar_id": self.calendar_id, "simulated": True})
        self._save(events)
        return event_id

    def update(self, event_id, **changes):
        """Update allowed fields (date, title, description, active) of one event in place."""
        allowed = {k: v for k, v in changes.items() if k in {"date", "title", "description", "active"}}
        events = self._load()
        for event in events:
            if event["id"] == event_id:
                event.update(allowed)
                self._save(events)
                return dict(event)
        raise KeyError(event_id)

    def events(self):
        """All events in the simulated calendar."""
        return self._load()


class SpritesCalendarConnector:
    """Live Google Calendar through the Sprite's Workspace connector (unverified until connected)."""

    simulated = False

    def __init__(self, calendar_id, base_url=None, client=None):
        self.calendar_id = calendar_id
        url = base_url if base_url is not None else os.environ.get("CANCELBY_CALENDAR_CONNECTOR_URL")
        self.transport = ConnectorTransport(url, "calendar", client)

    def find(self, event_key):
        """Look up our event by its private stable key."""
        result = self.transport.request("GET", f"/calendars/{self.calendar_id}/events",
                                        params={"privateExtendedProperty": f"cancelby_key={event_key}"})
        items = (result or {}).get("items", [])
        return {"id": items[0]["id"], "date": items[0].get("date")} if items else None

    def create(self, *, event_key, title, date, description):
        """Create an all-day event with no attendees and no notifications to guests."""
        start, end = _all_day(date)
        body = {"summary": title, "description": description, "start": start,
                "end": end, "attendees": [], "sendUpdates": "none",
                "extendedProperties": {"private": {"cancelby_key": event_key}}}
        result = self.transport.request("POST", f"/calendars/{self.calendar_id}/events", json_body=body)
        return str((result or {}).get("id", ""))

    def update(self, event_id, **changes):
        """Patch our own event in place; deactivation marks it transparent and prefixed, reactivation opaque."""
        body = {"sendUpdates": "none"}
        if "date" in changes:
            body["start"], body["end"] = _all_day(changes["date"])
        if "title" in changes:
            body["summary"] = changes["title"]
        if "description" in changes:
            body["description"] = changes["description"]
        if "active" in changes:
            body["transparency"] = "opaque" if changes["active"] else "transparent"
        return self.transport.request("PATCH", f"/calendars/{self.calendar_id}/events/{event_id}", json_body=body)
