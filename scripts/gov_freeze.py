"""Freeze integrity: public spec file hashes, contract freeze record and the fixtures SHA-256 manifest."""

import hashlib
import json
from pathlib import Path

from fixture_manifest import manifest_findings
from freeze_contracts import CONTRACT_NAMES, FREEZE_NAME, canonical_sha256

FREEZE_PATH = f"contracts/{FREEZE_NAME}"


def _sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def check_spec(root, policy):
    """Public spec files must match their frozen hashes exactly."""
    findings = []
    for rel, expected in sorted(policy["frozen_spec"].items()):
        path = Path(root) / rel
        if not path.is_file():
            findings.append(("freeze", rel, "frozen spec file is missing"))
        elif _sha256(path) != expected:
            findings.append(("freeze", rel, "frozen spec file changed (hash mismatch)"))
    return findings


def _check_record(root, name, record, findings):
    rel = f"contracts/{name}.schema.json"
    path = Path(root) / rel
    if record is None or record.get("file") != rel:
        findings.append(("freeze", FREEZE_PATH, f"missing or misdirected freeze record for {name}"))
        return
    if not path.is_file():
        findings.append(("freeze", rel, "frozen contract file is missing"))
        return
    if _sha256(path) != record.get("sha256"):
        findings.append(("freeze", rel, "contract bytes changed after freeze"))
    data = json.loads(path.read_text(encoding="utf-8"))
    if canonical_sha256(data) != record.get("canonical_sha256"):
        findings.append(("freeze", rel, "contract content changed after freeze"))


def check_contracts(root):
    """Every contract matches the hashes recorded in contracts/freeze.sha256.json."""
    path = Path(root) / FREEZE_PATH
    if not path.is_file():
        return [("freeze", FREEZE_PATH, "contract freeze record is missing")]
    freeze = json.loads(path.read_text(encoding="utf-8"))
    findings = []
    records = freeze.get("contracts", {})
    if set(records) != set(CONTRACT_NAMES):
        findings.append(("freeze", FREEZE_PATH, "freeze record must cover exactly the five contracts"))
    spec = Path(root) / freeze.get("source", {}).get("path", "")
    if not spec.is_file() or _sha256(spec) != freeze.get("source", {}).get("sha256"):
        findings.append(("freeze", FREEZE_PATH, "source spec hash differs from the freeze record"))
    for name in CONTRACT_NAMES:
        _check_record(root, name, records.get(name), findings)
    return findings


def check_fixtures(root):
    """Fixture files must match the SHA-256 manifest with no extra or missing files."""
    return [("freeze", "fixtures/", msg) for msg in manifest_findings(Path(root) / "fixtures")]


def run(root, policy):
    """All freeze findings for a repository root."""
    return check_spec(root, policy) + check_contracts(root) + check_fixtures(root)
