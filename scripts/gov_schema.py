"""JSON Schema validation: the controlling spec against its schema and the frozen wire contracts."""

import copy
import json
import re
from datetime import datetime
from pathlib import Path

import jsonschema

SPEC_PATH = "plan/CancelBy.R3.json"
SPEC_SCHEMA_PATH = "plan/CancelBy.R3.schema.json"
CONTRACT_NAMES = ("input", "reader", "failure", "verified", "reminders")


def _load_json(path, findings):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        findings.append(("schema", Path(path).name, f"unreadable JSON ({type(exc).__name__})"))
        return None


def validate_spec(root):
    """Validate plan/CancelBy.R3.json against plan/CancelBy.R3.schema.json."""
    findings = []
    schema = _load_json(Path(root) / SPEC_SCHEMA_PATH, findings)
    spec = _load_json(Path(root) / SPEC_PATH, findings)
    if schema is None or spec is None:
        return findings
    validator_cls = jsonschema.validators.validator_for(schema)
    try:
        validator_cls.check_schema(schema)
    except jsonschema.SchemaError as exc:
        return [("schema", SPEC_SCHEMA_PATH, f"invalid schema: {exc.message[:200]}")]
    validator = validator_cls(schema, format_checker=validator_cls.FORMAT_CHECKER)
    for error in validator.iter_errors(spec):
        pointer = "/" + "/".join(str(p) for p in error.absolute_path)
        findings.append(("schema", f"{SPEC_PATH}#{pointer}", error.message[:200]))
    return findings


_RFC3339 = re.compile(r"^\d{4}-\d{2}-\d{2}[Tt]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:[Zz]|[+-]\d{2}:\d{2})$")


def is_rfc3339_datetime(value):
    """Strict RFC 3339 date-time (offset required) using only the standard library."""
    if not isinstance(value, str):
        return True  # non-strings are a type question, not a format question
    if not _RFC3339.match(value):
        return False
    try:
        datetime.fromisoformat(value.upper().replace("Z", "+00:00"))
    except ValueError:
        return False
    return True


def contract_format_checker():
    """Draft 2020-12 format checker with date-time enforced without optional packages."""
    checker = copy.deepcopy(jsonschema.Draft202012Validator.FORMAT_CHECKER)
    checker.checks("date-time")(is_rfc3339_datetime)
    return checker


def contract_validator(schema):
    """Draft 2020-12 validator with date and date-time format checking for one contract schema."""
    jsonschema.Draft202012Validator.check_schema(schema)
    return jsonschema.Draft202012Validator(schema, format_checker=contract_format_checker())


def _check_one_contract(root, name, spec_contracts, findings):
    rel = f"contracts/{name}.schema.json"
    schema = _load_json(Path(root) / rel, findings)
    if schema is None:
        return
    if schema.get("$schema") != "https://json-schema.org/draft/2020-12/schema":
        findings.append(("schema", rel, "contract must declare JSON Schema draft 2020-12"))
    try:
        contract_validator(schema)
    except jsonschema.SchemaError as exc:
        findings.append(("schema", rel, f"invalid JSON Schema: {exc.message[:200]}"))
    if spec_contracts is not None and schema != spec_contracts.get(name):
        findings.append(("schema", rel, "contract differs from plan/CancelBy.R3.json /contracts"))


def validate_contracts(root):
    """Each contract file is a valid 2020-12 schema and equals its definition in the spec."""
    findings = []
    spec = _load_json(Path(root) / SPEC_PATH, findings)
    spec_contracts = spec.get("contracts") if spec else None
    if spec_contracts is not None and tuple(spec_contracts) != CONTRACT_NAMES:
        findings.append(("schema", SPEC_PATH, "spec /contracts must be exactly the five frozen contracts"))
    present = {p.name for p in (Path(root) / "contracts").glob("*.schema.json")}
    for extra in sorted(present - {f"{n}.schema.json" for n in CONTRACT_NAMES}):
        findings.append(("schema", f"contracts/{extra}", "unknown contract schema file"))
    for name in CONTRACT_NAMES:
        _check_one_contract(root, name, spec_contracts, findings)
    return findings


def run(root):
    """All schema findings for a repository root."""
    return validate_spec(root) + validate_contracts(root)
