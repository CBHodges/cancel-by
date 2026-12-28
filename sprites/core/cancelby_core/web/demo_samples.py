"""Initially populated judge-demo sample contracts, computed once per process from the bundled synthetic fixtures.

The real agent pipeline runs the `fourteen_documents` scenario in a throwaway sandbox (in-memory database,
manifest-pinned fixtures, simulated adapters, simulated clock). It never reads the owner database, Box,
Gmail or Calendar. Results are cached in memory and recomputed automatically after a restart.
"""

import shutil
import tempfile
import threading
from pathlib import Path

from . import demo_sample_rows
from .demo import SCENARIOS, DemoRuns

SCENARIO = "fourteen_documents"
AS_OF = SCENARIOS[SCENARIO]["as_of"]
_LOCK = threading.Lock()
_CACHE: dict[str, dict] = {}


def _compute(fixtures_dir):
    scratch = Path(tempfile.mkdtemp(prefix="cancelby-samples-"))
    try:
        runs = DemoRuns(fixtures_dir, scratch, max_runs=2, max_active=1)
        run_id = runs.start(SCENARIO)
        if not runs.wait(run_id, timeout=300):
            raise TimeoutError("sample run did not finish")
        view = runs.view(run_id)
        if view["error"]:
            raise RuntimeError(view["error"])
        agent = runs.latest_done()[0]
        fields = {item["id"]: item["result"].get("fields", {}) for item in agent.items.items()}
        return demo_sample_rows.build(view["items"], fields)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def _entry(fixtures_dir):
    key = str(Path(fixtures_dir).resolve())
    with _LOCK:
        entry = _CACHE.get(key)
        if entry is None or entry["failed"]:
            entry = {"done": threading.Event(), "rows": [], "failed": False}
            _CACHE[key] = entry
            threading.Thread(target=_fill, args=(entry, fixtures_dir), daemon=True).start()
    return entry


def _fill(entry, fixtures_dir):
    try:
        entry["rows"] = _compute(fixtures_dir)
    except Exception:  # noqa: BLE001 - the page shows an honest "not available" note and retries next time
        entry["failed"] = True
    finally:
        entry["done"].set()


def warm(fixtures_dir):
    """Start computing the samples in the background (idempotent)."""
    _entry(fixtures_dir)


def samples(fixtures_dir, timeout=120):
    """Page context: sample rows (sorted, server-rendered), summary counts and the simulated as-of date."""
    entry = _entry(fixtures_dir)
    ready = entry["done"].wait(timeout) and not entry["failed"]
    rows = [dict(r) for r in entry["rows"]] if ready else []
    return {"rows": rows, "as_of": AS_OF, "ready": ready, "summary": demo_sample_rows.summary(rows)}
