"""Bounded in-memory sliding-window rate limiter keyed by client IP (or any string key)."""

import threading
import time
from collections import OrderedDict, deque

MAX_KEYS = 10000


class RateLimiter:
    """Allow at most `limit` events per key within `window` seconds; tracked keys are pruned and capped."""

    def __init__(self, limit, window, max_keys=MAX_KEYS, clock=time.monotonic):
        self.limit, self.window, self.max_keys, self.clock = limit, window, max_keys, clock
        self.events = OrderedDict()
        self._lock = threading.Lock()

    def _prune(self, now):
        cutoff = now - self.window
        for key in [k for k, hits in self.events.items() if not hits or hits[-1] <= cutoff]:
            del self.events[key]

    def _hits(self, key, now):
        hits = self.events.get(key)
        if hits is None:
            if len(self.events) >= self.max_keys:
                self._prune(now)
            while len(self.events) >= self.max_keys:
                self.events.popitem(last=False)
            hits = self.events[key] = deque()
        cutoff = now - self.window
        while hits and hits[0] <= cutoff:
            hits.popleft()
        self.events.move_to_end(key)
        return hits

    def allow(self, key):
        """Record one event for `key` and return True, or return False (nothing recorded) when over the limit."""
        with self._lock:
            now = self.clock()
            hits = self._hits(key, now)
            if len(hits) >= self.limit:
                return False
            hits.append(now)
            return True
