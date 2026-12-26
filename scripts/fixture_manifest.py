"""Build and verify the fixtures SHA-256 manifest (hashes, media types, IDs and counted set)."""

import hashlib
import json
from pathlib import Path

from fixture_build import ORACLES_PATH, relative_path
from fixture_spec import AS_OF

MANIFEST_NAME = "manifest.sha256.json"
EXPECTED_ORIGINALS = 14


def sha256_hex(data):
    """Hex SHA-256 digest of bytes."""
    return hashlib.sha256(data).hexdigest()


def _entry(file_id, file_set, media, path, data):
    return {"id": file_id, "set": file_set, "media_type": media, "path": path,
            "byte_length": len(data), "sha256": sha256_hex(data)}


def build_manifest(definitions, outputs, sources):
    """Manifest dict covering every generated file; `sources` maps name -> (path, bytes)."""
    files = [_entry(d["id"], d["set"], d["media_type"], relative_path(d), outputs[relative_path(d)])
             for d in definitions]
    files.append(_entry("ORACLES", "expected", "application/json", ORACLES_PATH, outputs[ORACLES_PATH]))
    counts = {}
    for item in files:
        counts[item["set"]] = counts.get(item["set"], 0) + 1
    return {
        "version": "1.0",
        "as_of": AS_OF,
        "generator": "scripts/generate_fixtures.py",
        "sources": {name: {"path": path, "sha256": sha256_hex(data)} for name, (path, data) in sources.items()},
        "counts": counts,
        "files": files,
    }


def manifest_bytes(manifest):
    """Stable serialized manifest bytes."""
    return (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _on_disk(fixtures_dir):
    root = Path(fixtures_dir)
    return {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()} - {MANIFEST_NAME}


def verify_manifest(fixtures_dir):
    """Compare files on disk with the manifest and return counted findings (all zero = clean)."""
    root = Path(fixtures_dir)
    manifest = json.loads((root / MANIFEST_NAME).read_text(encoding="utf-8"))
    listed = {item["path"]: item for item in manifest["files"]}
    present = _on_disk(root)
    mismatches, missing = [], sorted(set(listed) - present)
    for path in sorted(set(listed) & present):
        data = (root / path).read_bytes()
        if sha256_hex(data) != listed[path]["sha256"] or len(data) != listed[path]["byte_length"]:
            mismatches.append(path)
    originals = [i for i in manifest["files"] if i["set"] == "original"]
    unique = {(i["id"], i["sha256"]) for i in originals}
    return {
        "unique_originals": len(unique) if len({i["sha256"] for i in originals}) == len(originals) else 0,
        "unexpected_files": sorted(present - set(listed)),
        "missing_files": missing,
        "hash_mismatches": mismatches,
    }


def manifest_findings(fixtures_dir):
    """Human-readable problems (empty list when the manifest is clean)."""
    if not (Path(fixtures_dir) / MANIFEST_NAME).is_file():
        return [f"{MANIFEST_NAME} is missing"]
    result = verify_manifest(fixtures_dir)
    problems = [f"unexpected fixture file: {p}" for p in result["unexpected_files"]]
    problems += [f"manifest file missing on disk: {p}" for p in result["missing_files"]]
    problems += [f"hash mismatch: {p}" for p in result["hash_mismatches"]]
    if result["unique_originals"] != EXPECTED_ORIGINALS:
        problems.append(f"expected {EXPECTED_ORIGINALS} unique originals, found {result['unique_originals']}")
    return problems
