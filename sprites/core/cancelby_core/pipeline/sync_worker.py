"""Box sync scheduling: one sync at a time, run inline or in the background (owner click or notifier wake)."""

import threading

from . import runs


class SyncWorker:
    """Serializes Box sync runs so owner clicks and the morning notifier never overlap."""

    def __init__(self, agent):
        self.agent = agent
        self.lock = threading.Lock()
        self.current = None

    def run_now(self):
        """Blocking sync (waits for any running sync first); returns the run id."""
        with self.lock:
            tl = self.agent.timeline()
            self.current = tl.run_id
            return runs.box_sync(self.agent, tl)

    def start(self):
        """Background sync; returns (run_id, started). A sync already in progress is reused."""
        if not self.lock.acquire(blocking=False):
            return self.current, False
        tl = self.agent.timeline()
        self.current = tl.run_id

        def work():
            try:
                runs.box_sync(self.agent, tl)
            finally:
                self.lock.release()
        threading.Thread(target=work, daemon=True).start()
        return tl.run_id, True
