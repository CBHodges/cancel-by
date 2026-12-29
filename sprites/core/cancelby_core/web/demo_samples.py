"""Initially populated judge-demo sample contracts, computed once per process from the bundled synthetic fixtures.

The real agent pipeline runs the `fourteen_documents` scenario in a throwaway sandbox (in-memory database,
manifest-pinned fixtures, simulated adapters, simulated clock). It never reads the owner database, Box,
Gmail or Calendar. Results are cached in memory; after a restart they are served at once from a key-matched
disk cache or the bundled precomputed snapshot, and recomputed in the background only when inputs changed.
"""

import shutil
import tempfile
import threading
from pathlib import Path

from . import demo_sample_rows, demo_samples_cache
from .demo import SCENARIOS, DemoRuns

SCENARIO = "fourteen_documents"
AS_OF = SCENARIOS[SCENARIO]["as_of"]
_LOCK = threading.Lock()
_CACHE: dict[tuple[str, str], dict] = {}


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


def _entry(fixtures_dir, cache_dir=None):
    key = (str(Path(fixtures_dir).resolve()), str(Path(cache_dir).resolve()) if cache_dir else "")
    with _LOCK:
        entry = _CACHE.get(key)
        if entry is not None and not entry["failed"]:
            return entry
        cached = demo_samples_cache.load(fixtures_dir, SCENARIO, AS_OF, cache_dir=cache_dir)
        if cached:
            entry = {"done": threading.Event(), "rows": cached, "failed": False}
            entry["done"].set()
            _CACHE[key] = entry
            return entry
        entry = {"done": threading.Event(), "rows": [], "failed": False}
        _CACHE[key] = entry
        threading.Thread(target=_fill, args=(entry, fixtures_dir, cache_dir), daemon=True).start()
    return entry


def _persist(fixtures_dir, cache_dir, rows):
    key = demo_samples_cache.cache_key(fixtures_dir, SCENARIO, AS_OF)
    path = Path(cache_dir) / demo_samples_cache.CACHE_FILENAME
    try:
        demo_samples_cache.save(path, key, SCENARIO, AS_OF, rows)
    except OSError:
        pass  # a read-only data dir must never break the demo; rows stay cached in memory


def _fill(entry, fixtures_dir, cache_dir=None):
    try:
        rows = _compute(fixtures_dir)
        entry["rows"] = rows
        if cache_dir:
            _persist(fixtures_dir, cache_dir, rows)
    except Exception:  # noqa: BLE001 - the page shows an honest "not available" note and retries next time
        entry["failed"] = True
    finally:
        entry["done"].set()


def warm(fixtures_dir, cache_dir=None):
    """Start computing the samples in the background, or load them from cache (idempotent)."""
    _entry(fixtures_dir, cache_dir)


def samples(fixtures_dir, timeout=120, cache_dir=None):
    """Page context: sample rows (sorted, server-rendered), summary counts and the simulated as-of date."""
    entry = _entry(fixtures_dir, cache_dir)
    ready = entry["done"].wait(timeout) and not entry["failed"]
    rows = [dict(r) for r in entry["rows"]] if ready else []
    return {"rows": rows, "as_of": AS_OF, "ready": ready, "summary": demo_sample_rows.summary(rows)}
