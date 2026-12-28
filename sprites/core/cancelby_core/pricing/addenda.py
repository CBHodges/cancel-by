"""Hash-pinned synthetic pricing addenda: separate, clearly labelled documents attached to demo fixtures.

The frozen demo fixtures state no prices. Each addendum under pricing/addenda/ is its own synthetic
document with its own SHA-256 in manifest.sha256.json. An addendum attaches only to the exact fixture
bytes it names, or (for re-delivered copies of the same synthetic document) to text that carries the
synthetic-document marker plus the same company and subscription ID. Real documents never match.
"""

import functools
import hashlib
import json
from pathlib import Path

ADDENDA_DIR = Path(__file__).resolve().parent / "addenda"
MANIFEST = "manifest.sha256.json"
SYNTHETIC_MARKER = "SYNTHETIC DEMONSTRATION DOCUMENT - NOT A REAL CONTRACT"


@functools.lru_cache(maxsize=4)
def load(directory=ADDENDA_DIR):
    """(entries with verified text, known fixture hashes); entries whose bytes fail their hash are dropped."""
    directory = Path(directory)
    try:
        manifest = json.loads((directory / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return (), frozenset()
    entries = []
    for entry in manifest.get("files", []):
        try:
            data = (directory / Path(entry["path"]).name).read_bytes()
        except (OSError, KeyError):
            continue
        if hashlib.sha256(data).hexdigest() == entry.get("sha256"):
            entries.append({**entry, "text": data.decode("utf-8")})
    return tuple(entries), frozenset(manifest.get("known_fixture_sha256", {}).values())


def digest(directory=ADDENDA_DIR):
    """Short fingerprint of the active addenda set (cost records are recomputed when it changes)."""
    entries, _ = load(directory)
    joined = ",".join(sorted(e["sha256"] for e in entries))
    return hashlib.sha256(joined.encode("ascii")).hexdigest()[:12]


def _same_synthetic(entry, text):
    return (SYNTHETIC_MARKER in text and f"Company: {entry['company']}" in text
            and f"Subscription ID: {entry['subscription_id']}." in text)


def for_document(original_sha256, text, directory=ADDENDA_DIR):
    """[(addendum file name, addendum text)] that attach to one document (usually none)."""
    entries, known = load(directory)
    exact = [e for e in entries if e["attaches_to_sha256"] == original_sha256]
    if exact or original_sha256 in known:
        return [(e["path"], e["text"]) for e in exact]
    return [(e["path"], e["text"]) for e in entries if _same_synthetic(e, text or "")]
