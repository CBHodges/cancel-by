"""Single job: deterministic cache key, snapshot lookup and atomic disk persistence for judge-demo sample rows.

The key hashes the scenario, the as-of date, every bundled fixture file and the core and reader source, so a
snapshot or disk cache is only ever served when it was built from exactly the same inputs. Text files are hashed
with CRLF normalized to LF so Windows, Linux CI and the Fly Sprite all compute the same key.
"""

import hashlib
import importlib.util
import json
import os
import tempfile
from pathlib import Path

SNAPSHOT_PATH = Path(__file__).with_name("demo_samples_snapshot.json")
CACHE_FILENAME = "demo_samples_cache.json"
_TEXT_SUFFIXES = {".py", ".json", ".txt", ".md", ".csv", ".html", ".css", ".js"}


def _files(base, suffix=None):
    """Files under base sorted by POSIX relative path, skipping bytecode caches."""
    base = Path(base)
    if not base.is_dir():
        return []
    found = []
    for path in base.rglob("*"):
        if not path.is_file() or "__pycache__" in path.parts or path.suffix == ".pyc":
            continue
        if suffix is None or path.suffix == suffix:
            found.append((path.relative_to(base).as_posix(), path))
    return sorted(found)


def _reader_dir():
    try:
        spec = importlib.util.find_spec("cancelby_reader")
    except (ImportError, ValueError):
        spec = None
    if spec is not None and spec.submodule_search_locations:
        return Path(list(spec.submodule_search_locations)[0])
    return Path(__file__).resolve().parents[3] / "reader" / "cancelby_reader"


def _feed(digest, label, files):
    for rel, path in files:
        data = path.read_bytes()
        if path.suffix.lower() in _TEXT_SUFFIXES:
            data = data.replace(b"\r\n", b"\n")
        digest.update(f"{label}/{rel}\0{len(data)}\0".encode("utf-8"))
        digest.update(data)


def cache_key(fixtures_dir, scenario, as_of):
    """SHA-256 hex digest over scenario, as-of date, fixtures and core/reader source."""
    digest = hashlib.sha256()
    digest.update(f"scenario={scenario}\0as_of={as_of}\0".encode("utf-8"))
    _feed(digest, "fixtures", _files(fixtures_dir))
    _feed(digest, "cancelby_core", _files(Path(__file__).resolve().parents[1], ".py"))
    _feed(digest, "cancelby_reader", _files(_reader_dir(), ".py"))
    return digest.hexdigest()


def _read(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return None
    return data if isinstance(data, dict) else None


def load(fixtures_dir, scenario, as_of, cache_dir=None, snapshot_path=None):
    """Rows from the disk cache or bundled snapshot when their key matches exactly, else None."""
    key = cache_key(fixtures_dir, scenario, as_of)
    candidates = [Path(cache_dir) / CACHE_FILENAME] if cache_dir else []
    candidates.append(Path(snapshot_path) if snapshot_path else SNAPSHOT_PATH)
    for path in candidates:
        if not path.is_file():
            continue
        data = _read(path)
        if data is None:
            continue
        rows = data.get("rows")
        if (data.get("key") == key and data.get("scenario") == scenario and data.get("as_of") == as_of
                and isinstance(rows, list) and len(rows) > 0):
            return rows
    return None


def save(path, key, scenario, as_of, rows):
    """Atomically write the rows with their key (temp file in the same directory, then os.replace)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"key": key, "scenario": scenario, "as_of": as_of, "rows": rows}
    text = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    fd, tmp = tempfile.mkstemp(prefix=".demo_samples_", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
