"""Public judge demo: isolated sandbox runs of fixed scenarios with a live, step-by-step Agent Timeline.

Every demo run gets its own in-memory database, quarantine scratch folder and simulated Box outbox,
uses only local/simulated adapters, and can never reach the owner's data or any external service.
"""

import secrets
import shutil
import threading
from datetime import date
from pathlib import Path

from ..analysis import alert_preview, costs, directions
from ..clock import Clock
from ..connectors.box import LocalBoxFolder
from ..connectors.reader_client import LocalQuarantineReader
from ..extraction.offline import OfflineExtractor
from ..pipeline import runs, state
from ..pipeline.agent import Agent
from ..settings import CoreSettings
from ..storage.db import Database
from .demo_pin import ManifestPinnedReader, pinned_hashes

ORIGINALS = sorted(f"originals/{n}" for n in (
    "F01_monthly.txt", "F02_annual_contract.pdf", "F03_trial.eml", "F04_explicit_timezone.txt",
    "F05_thirty_days.txt", "F06_three_months.pdf", "F07_weekdays.txt", "F08_leap_year.txt",
    "F09_past_renewal.txt", "F10_nonrenewing.txt", "F11_missing_notice.txt", "F12_conflicting_email.eml",
    "F13_malicious_invoice.txt", "F14_scanned.pdf"))
SCENARIOS = {
    "walking_skeleton": {"title": "Quick Demo: 2 Contracts", "as_of": "2027-01-09", "ocr": False,
                         "summary": "Watch the agent read 2 sample contracts and prove each cancel-by date",
                         "files": ["originals/F05_thirty_days.txt", "outside_kg/WS01_walking_skeleton.txt"]},
    "trick_invoice": {"title": "Security Test: Fake Invoice Trap", "as_of": "2027-01-01", "ocr": False,
                      "summary": "Tests a prompt-injection attack - proves the air-gapped reader blocks it",
                      "files": ["originals/F13_malicious_invoice.txt"]},
    "fourteen_documents": {"title": "Full Scan: All 14 Contracts", "as_of": "2027-01-01", "ocr": True,
                           "summary": "Scans every sample contract, flags missing dates, and builds morning alerts",
                           "files": ORIGINALS},
}
NOTE = ("Public demo: simulated delivery preview only. No email is sent and no calendar event is created; "
        "the notifier Sprite delivers to the owner demo address at 8:00 AM America/New_York.")


def _rows(agent):
    """Sandbox Table of Contents rows with contract cost and money direction (no owner name in the sandbox)."""
    return directions.attach(agent, costs.attach(agent, state.table_of_contents(agent)))


class DemoRuns:
    """Starts and tracks sandboxed demo runs (bounded in number and concurrency)."""

    def __init__(self, fixtures_dir, scratch_root, max_runs=12, max_active=2):
        self.fixtures_dir = Path(fixtures_dir)
        self.scratch_root = Path(scratch_root)
        self.max_runs = max_runs
        self.active = threading.BoundedSemaphore(max_active)
        self.runs = {}
        self.lock = threading.Lock()
        self.pinned = pinned_hashes(self.fixtures_dir)

    def _agent(self, scenario, sandbox):
        spec = SCENARIOS[scenario]
        settings = CoreSettings(data_dir=sandbox, feature_ocr=spec["ocr"], opt_in_fallbacks=True,
                                as_of=spec["as_of"])
        box = LocalBoxFolder(self.fixtures_dir, sandbox / "box-outbox", names=spec["files"])
        reader = ManifestPinnedReader(LocalQuarantineReader(sandbox / "quarantine"), self.pinned)
        return Agent(Database(":memory:"), Clock(as_of=spec["as_of"]), settings, reader, OfflineExtractor(), box)

    def _prune(self):
        while len(self.runs) >= self.max_runs:
            oldest = next(iter(self.runs))
            run = self.runs.pop(oldest)
            if run["done"].is_set():
                shutil.rmtree(run["sandbox"], ignore_errors=True)

    def start(self, scenario):
        """Start a scenario in the background; returns its run id. Raises KeyError for unknown scenarios."""
        if scenario not in SCENARIOS:
            raise KeyError(scenario)
        if not self.active.acquire(blocking=False):
            raise RuntimeError("demo is busy; try again in a moment")
        try:
            with self.lock:
                self._prune()
                sandbox = self.scratch_root / f"demo-{secrets.token_hex(6)}"
                agent = self._agent(scenario, sandbox)
                tl = agent.timeline()
                run = {"scenario": scenario, "agent": agent, "tl": tl, "sandbox": sandbox, "error": None,
                       "done": threading.Event(), "preview": []}
                self.runs[tl.run_id] = run
        except Exception:
            self.active.release()
            raise
        threading.Thread(target=self._execute, args=(run,), daemon=True).start()
        return tl.run_id

    def _execute(self, run):
        try:
            runs.box_sync(run["agent"], run["tl"])
            projection = state.projection(run["agent"], date.fromisoformat(SCENARIOS[run["scenario"]]["as_of"]))
            run["preview"] = alert_preview.preview(projection)
            run["tl"].step("alert", "simulated", "simulated", note=NOTE, **alert_preview.summary(run["preview"]))
        except Exception as exc:  # noqa: BLE001 - surfaced in the timeline view, never swallowed silently
            run["error"] = type(exc).__name__
        finally:
            run["done"].set()
            self.active.release()

    def view(self, run_id, after=0):
        """Timeline events since `after`, completion flag and the resulting Table of Contents."""
        run = self.runs.get(run_id)
        if run is None:
            return None
        done = run["done"].is_set()
        return {"run_id": run_id, "scenario": run["scenario"], "title": SCENARIOS[run["scenario"]]["title"],
                "as_of": SCENARIOS[run["scenario"]]["as_of"], "simulated_clock": True,
                "events": run["tl"].events(after), "done": done, "error": run["error"],
                "items": _rows(run["agent"]) if done else [],
                "alert_preview": run["preview"] if done else [], "note": NOTE}

    def latest_done(self):
        """(agent, as_of) of the most recent successfully finished run, or None."""
        for run in reversed(list(self.runs.values())):
            if run["done"].is_set() and not run["error"]:
                return run["agent"], SCENARIOS[run["scenario"]]["as_of"]
        return None

    def wait(self, run_id, timeout=120):
        """Block until a run finishes (used by tests and the CLI)."""
        run = self.runs[run_id]
        return run["done"].wait(timeout)
