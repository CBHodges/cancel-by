"""Injectable clock: UTC timestamps and the America/New_York calendar day used as as_of."""

from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

EASTERN = ZoneInfo("America/New_York")


class Clock:
    """Real clock, optionally pinned to a simulated as_of date (judge demo and Walking Skeleton)."""

    def __init__(self, as_of=None, now=None):
        self.fixed_as_of = date.fromisoformat(as_of) if isinstance(as_of, str) else as_of
        self.fixed_now = now

    @property
    def simulated(self):
        """True when the calendar date is pinned rather than read from the system."""
        return self.fixed_as_of is not None

    def now(self):
        """Aware UTC now (pinned when a fixed instant is configured)."""
        return self.fixed_now or datetime.now(timezone.utc)

    def stamp(self):
        """RFC 3339 UTC timestamp for records."""
        return self.now().astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")

    def as_of(self):
        """The Eastern calendar day used for days-remaining and recurrence projection."""
        return self.fixed_as_of or self.now().astimezone(EASTERN).date()
