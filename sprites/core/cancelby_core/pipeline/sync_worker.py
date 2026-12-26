"""Sync scheduling: one sync at a time (Box, then the AgentMail inbox when attached), inline or in the background."""

import threading

from ..inbox.inbox_sync import sync_inbox
from . import runs


class SyncWorker:
    """Serializes Box and inbox syncs so owner clicks and the morning notifier never overlap."""

    def __init__(self, agent, inbox=None):
        self.agent = agent
        self.inbox = inbox
        self.lock = threading.Lock()
        self.current = None

    def _poll_inbox_if_attached(self):
        """After a Box sync, poll AgentMail too (its own timeline run) when the connector is attached."""
        try:
            if self.inbox is not None and self.inbox.connected():
                sync_inbox(self.agent, self.inbox, self.agent.timeline())
        except Exception:  # noqa: BLE001 - an inbox problem must never fail the Box sync that preceded it
            return

    def run_now(self):
        """Blocking sync (waits for any running sync first); returns the Box run id."""
        with self.lock:
            tl = self.agent.timeline()
            self.current = tl.run_id
            run_id = runs.box_sync(self.agent, tl)
            self._poll_inbox_if_attached()
            return run_id

    def inbox_now(self):
        """Blocking AgentMail inbox sync; returns its summary (status not_connected when not attached)."""
        with self.lock:
            tl = self.agent.timeline()
            self.current = tl.run_id
            return sync_inbox(self.agent, self.inbox, tl)

    def start(self):
        """Background sync; returns (run_id, started). A sync already in progress is reused."""
        if not self.lock.acquire(blocking=False):
            return self.current, False
        tl = self.agent.timeline()
        self.current = tl.run_id

        def work():
            try:
                runs.box_sync(self.agent, tl)
                self._poll_inbox_if_attached()
            finally:
                self.lock.release()
        threading.Thread(target=work, daemon=True).start()
        return tl.run_id, True
