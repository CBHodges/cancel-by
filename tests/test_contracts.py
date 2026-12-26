"""T_CONTRACT: frozen wire contracts validate positive samples and refuse malformed ones."""

import hashlib
import json

import pytest

import freeze_contracts
import gov_freeze
import gov_schema
from contract_samples import malformed_samples, valid_samples

NAMES = ("input", "reader", "failure", "verified", "reminders")


def _load(root, name):
    return json.loads((root / "contracts" / f"{name}.schema.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def validators(root):
    return {name: gov_schema.contract_validator(_load(root, name)) for name in NAMES}


def test_exactly_five_contracts_frozen(root):
    files = sorted(p.name for p in (root / "contracts").iterdir())
    assert files == sorted([f"{n}.schema.json" for n in NAMES] + ["freeze.sha256.json"])


@pytest.mark.parametrize("name", NAMES)
def test_contract_equals_public_spec(root, spec, name):
    assert _load(root, name) == spec["contracts"][name]


@pytest.mark.parametrize("name", NAMES)
def test_contract_bytes_match_freeze_record(root, name):
    freeze = json.loads((root / "contracts" / "freeze.sha256.json").read_text(encoding="utf-8"))
    data = (root / "contracts" / f"{name}.schema.json").read_bytes()
    record = freeze["contracts"][name]
    assert hashlib.sha256(data).hexdigest() == record["sha256"]
    assert freeze_contracts.canonical_sha256(json.loads(data)) == record["canonical_sha256"]
    assert record["$id"] == f"urn:cancelby:wire:{name}:1"
    assert b"\r" not in data


def test_freeze_record_tracks_source_spec(root):
    freeze = json.loads((root / "contracts" / "freeze.sha256.json").read_text(encoding="utf-8"))
    spec_hash = hashlib.sha256((root / "spec" / "public_spec.json").read_bytes()).hexdigest()
    assert freeze["status"] == "frozen"
    assert freeze["source"] == {"path": "spec/public_spec.json", "pointer": "/contracts", "sha256": spec_hash}


def test_fresh_extraction_matches_committed_files(root):
    assert freeze_contracts.main(["--root", str(root), "--check"]) == 0


def _object_schemas(node):
    if isinstance(node, dict):
        if node.get("type") == "object":
            yield node
        for value in node.values():
            yield from _object_schemas(value)
    elif isinstance(node, list):
        for value in node:
            yield from _object_schemas(value)


@pytest.mark.parametrize("name", NAMES)
def test_every_object_refuses_unknown_fields(root, name):
    objects = list(_object_schemas(_load(root, name)))
    assert objects
    assert all(obj.get("additionalProperties") is False for obj in objects)


@pytest.mark.parametrize("name", NAMES)
def test_contract_is_valid_draft_2020_12(root, name):
    schema = _load(root, name)
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    gov_schema.contract_validator(schema)


def test_input_contract_locks_10_mib_limit(root):
    assert _load(root, "input")["properties"]["byte_length"]["maximum"] == 10 * 1024 * 1024


def test_verified_contract_requires_human_or_native_review(root):
    assert _load(root, "verified")["properties"]["review"]["enum"] == ["native_verified", "image_confirmed"]


@pytest.mark.parametrize("name,index", [(n, i) for n, msgs in valid_samples().items() for i in range(len(msgs))])
def test_valid_sample_accepted(validators, name, index):
    message = valid_samples()[name][index]
    assert list(validators[name].iter_errors(message)) == []


@pytest.mark.parametrize("name,label,message", malformed_samples(), ids=lambda v: v if isinstance(v, str) else None)
def test_malformed_sample_rejected(validators, name, label, message):
    assert list(validators[name].iter_errors(message)), f"{name}: {label} was accepted"


def test_t_contract_expected_fields(validators):
    """T_CONTRACT expected fields: invalid_accepted = 0 and valid_rejected = 0 across every boundary."""
    valid_rejected = sum(1 for name, msgs in valid_samples().items()
                         for msg in msgs if not validators[name].is_valid(msg))
    invalid_accepted = sum(1 for name, _, msg in malformed_samples() if validators[name].is_valid(msg))
    covered = {name for name, _, _ in malformed_samples()}
    assert covered == set(NAMES)
    assert {"invalid_accepted": invalid_accepted, "valid_rejected": valid_rejected} == \
        {"invalid_accepted": 0, "valid_rejected": 0}


@pytest.mark.parametrize("value,ok", [("2027-01-16T23:59:59-05:00", True), ("2027-01-07T15:30:00Z", True),
                                      ("2027-01-07T15:30:00.5+09:00", True), ("2027-01-07T15:30:00", False),
                                      ("2027-02-30T00:00:00Z", False), ("2027-01-07 15:30:00Z", False)])
def test_rfc3339_datetime_checker(value, ok):
    assert gov_schema.is_rfc3339_datetime(value) is ok


def test_contract_ownership_matches_work_order(policy):
    owners = policy["contract_ownership"]
    assert (owners["input"]["producer"], owners["input"]["consumer"]) == ("core", "reader")
    assert owners["verified"]["producer"] == "core"
    assert owners["reminders"]["consumer"] == "notifier"
    assert {owners[n]["producer"] for n in ("reader", "failure")} == {"reader"}


def test_changed_contract_is_detected(repo_copy):
    path = repo_copy / "contracts" / "reminders.schema.json"
    schema = json.loads(path.read_text(encoding="utf-8"))
    schema["properties"]["items"]["items"]["additionalProperties"] = True
    path.write_bytes(freeze_contracts.contract_bytes(schema))
    freeze_hits = gov_freeze.check_contracts(repo_copy)
    schema_hits = gov_schema.validate_contracts(repo_copy)
    assert any("reminders.schema.json" in loc for _, loc, _ in freeze_hits)
    assert any("differs from spec/public_spec.json" in msg for _, _, msg in schema_hits)


def test_reformatted_contract_bytes_are_detected(repo_copy):
    path = repo_copy / "contracts" / "input.schema.json"
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    messages = [msg for _, _, msg in gov_freeze.check_contracts(repo_copy)]
    assert messages == ["contract bytes changed after freeze"]


def test_unknown_or_missing_contract_is_detected(repo_copy):
    (repo_copy / "contracts" / "extra.schema.json").write_text("{}", encoding="utf-8")
    (repo_copy / "contracts" / "failure.schema.json").unlink()
    messages = [msg for _, _, msg in gov_schema.validate_contracts(repo_copy) + gov_freeze.check_contracts(repo_copy)]
    assert "unknown contract schema file" in messages
    assert "frozen contract file is missing" in messages
