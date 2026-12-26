"""Read-only helpers for G2 tests: frozen fixture bytes, oracles and wire contract schemas."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "fixtures"
CONTRACTS = ROOT / "contracts"


def _oracles():
    return json.loads((FIXTURES / "expected" / "oracles.json").read_text(encoding="utf-8"))


def fixture_path(fixture_id):
    """Path of a frozen fixture file by ID (F01-F14, WS01, F14_blank_variant)."""
    return FIXTURES / _oracles()["fixtures"][fixture_id]["file"]


def fixture_bytes(fixture_id):
    """Exact bytes of a frozen fixture file."""
    return fixture_path(fixture_id).read_bytes()


def oracle(fixture_id):
    """Frozen oracle entry (read-only) for a fixture ID."""
    return _oracles()["fixtures"][fixture_id]["oracle"]


def contract_schema(name):
    """Frozen wire contract schema by name (input, reader, failure, verified, reminders)."""
    return json.loads((CONTRACTS / f"{name}.schema.json").read_text(encoding="utf-8"))
