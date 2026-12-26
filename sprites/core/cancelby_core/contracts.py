"""Frozen wire-contract validation (Draft 2020-12 with date and date-time format checks)."""

import copy
import json
import os
import re
from datetime import datetime
from functools import lru_cache
from pathlib import Path

import jsonschema

NAMES = ("input", "reader", "failure", "verified", "reminders")
_RFC3339 = re.compile(r"^\d{4}-\d{2}-\d{2}[Tt]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:[Zz]|[+-]\d{2}:\d{2})$")


class ContractError(ValueError):
    """A message does not conform to its frozen contract."""


def contracts_dir():
    """Directory holding the frozen schemas (env CANCELBY_CONTRACTS_DIR or the repository copy)."""
    default = Path(__file__).resolve().parents[3] / "contracts"
    return Path(os.environ.get("CANCELBY_CONTRACTS_DIR", default))


def _datetime_ok(value):
    if not isinstance(value, str):
        return True
    if not _RFC3339.match(value):
        return False
    try:
        datetime.fromisoformat(value.upper().replace("Z", "+00:00"))
    except ValueError:
        return False
    return True


@lru_cache(maxsize=None)
def validator(name, directory=None):
    """Cached validator for one frozen contract."""
    if name not in NAMES:
        raise ContractError(f"unknown contract {name}")
    path = Path(directory or contracts_dir()) / f"{name}.schema.json"
    schema = json.loads(path.read_text(encoding="utf-8"))
    checker = copy.deepcopy(jsonschema.Draft202012Validator.FORMAT_CHECKER)
    checker.checks("date-time")(_datetime_ok)
    return jsonschema.Draft202012Validator(schema, format_checker=checker)


def validate(name, message):
    """Raise ContractError when a message violates the named contract; return the message otherwise."""
    errors = sorted(validator(name).iter_errors(message), key=lambda e: list(e.absolute_path))
    if errors:
        first = errors[0]
        where = "/" + "/".join(str(p) for p in first.absolute_path)
        raise ContractError(f"{name} contract violation at {where}: {first.message[:160]}")
    return message


def is_valid(name, message):
    """Boolean form of validate()."""
    return not any(True for _ in validator(name).iter_errors(message))
