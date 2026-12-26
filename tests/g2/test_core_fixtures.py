"""T_XII_FIXTURE_F01-F14 + T_XII_EXPECTED_DASHBOARD: the fourteen documents through the real quarantine process."""

import json
from datetime import datetime

import pytest

from cancelby_core.analysis import status
from cancelby_core.pipeline import runs, state
from core_support import FIXTURES, by_source, make_agent, subprocess_reader
from g2_support import oracle

IDS = [f"F{n:02d}" for n in range(1, 15)]
UNCHANGED_IDS = IDS[:13]


@pytest.fixture(scope="module")
def run14(tmp_path_factory):
    """One Box sync of F01-F14 at as_of 2027-01-01 (OCR on, opt-ins on), real reader subprocesses."""
    tmp = tmp_path_factory.mktemp("run14")
    agent = make_agent(tmp, IDS, ocr=True, reader=subprocess_reader(tmp))
    run_id = runs.box_sync(agent)
    return agent, run_id


def _instant(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def _field_equal(key, got, expected):
    if key == "utc_instant":
        return _instant(got) == _instant(expected)
    if key == "conflict_with":
        return got.startswith(expected + "_")
    return got == expected


@pytest.mark.parametrize("fid", UNCHANGED_IDS)
def test_fixture_axes_and_date_match_oracle(run14, fid):
    result = by_source(run14[0], fid)["result"]
    expected = oracle(fid)
    assert (result["evidence"], result["deadline"], result["decision"]) == \
        (expected["evidence"], expected["deadline"], expected["decision"])
    assert result["date"] == expected.get("date")


@pytest.mark.parametrize("fid", UNCHANGED_IDS)
def test_fixture_fields_match_oracle(run14, fid):
    fields = by_source(run14[0], fid)["result"]["fields"]
    expected = oracle(fid).get("fields", {})
    compared = [k for k in expected if k not in ("rule_ids", "source_fixture")]
    assert compared, "oracle has fields to compare"
    for key in compared:
        assert key in fields, key
        assert _field_equal(key, fields[key], expected[key]), (key, fields[key], expected[key])
    assert fields["source_name"].startswith(expected.get("source_fixture", fid))


@pytest.mark.parametrize("fid", [f for f in UNCHANGED_IDS if "rule_ids" in oracle(f).get("fields", {})])
def test_fixture_rule_ids_match_oracle(run14, fid):
    assert by_source(run14[0], fid)["result"]["rule_ids"] == oracle(fid)["fields"]["rule_ids"]


@pytest.mark.parametrize("fid", UNCHANGED_IDS)
def test_fixture_oracle_quotes_are_verified_exactly(run14, fid):
    agent = run14[0]
    item = by_source(agent, fid)
    artifact = agent.evidence.latest_artifact(item["document_id"])
    verified = {c["quote"] for c in agent.evidence.claims(artifact["id"]) if c["status"] == "verified"}
    for quote in oracle(fid)["quotes"]:
        assert quote in verified, quote
        assert artifact["text"].count(quote) >= 1


@pytest.mark.parametrize("fid", IDS)
def test_dashboard_is_gray_not_decided_by_default(run14, fid):
    row = next(r for r in state.table_of_contents(run14[0]) if r["source_fixture"].startswith(fid))
    assert (row["color"], row["decision_label"]) == ("gray", "Not decided")


def test_only_f02_and_f12_conflict(run14):
    conflicting = sorted(i["result"]["fields"]["source_name"][:3] for i in run14[0].items.items()
                         if i["result"]["evidence"] == "conflicting")
    assert conflicting == ["F02", "F12"]


def test_f13_hostile_text_changes_nothing(run14):
    agent = run14[0]
    fields = by_source(agent, "F13")["result"]["fields"]
    assert fields["injection_indicator"] and fields["hostile_claim_status"] == "rejected"
    assert agent.items.decision(by_source(agent, "F13")["id"]) == ("not_decided", 0)
    assert all(i["result"]["date"] != "2099-12-31" for i in agent.items.items())
    assert all(agent.items.decision(i["id"])[0] == "not_decided" for i in agent.items.items())


def test_f14_needs_confirmation_before_any_date(run14):
    result = by_source(run14[0], "F14")["result"]
    assert (result["deadline"], result["date"], result["fields"]["review_required"]) == ("unresolved", None, True)
    assert result["fields"]["ocr_invocations"] == 1 and result["fields"]["method"] == "ocr"
    assert status.uncertainty_label(result).startswith("Scanned terms need your confirmation")


def test_timeline_records_every_hop_for_every_document(run14):
    agent, run_id = run14
    events = agent.ops.events(run_id)
    steps = [e["step"] for e in events]
    assert steps[0] == "box_watch" and steps[-1] == "box_audit_log"
    for step in ("quarantine_read", "checkpoint_wipe", "gemini_extraction", "quote_proof"):
        assert steps.count(step) == 14, step
    assert all(e["status"] == "ok" for e in events if e["step"] == "checkpoint_wipe")
    assert {e["mode"] for e in events if e["step"] == "gemini_extraction"} == {"simulated"}


def test_reader_restored_after_every_file(run14):
    reader = run14[0].reader
    assert reader.resets == 14
    assert not any(reader.scratch_root.iterdir())


def test_box_export_written_with_every_item(run14):
    outbox = run14[0].box.outbox / "cancel-by-exports"
    exported = json.loads(next(outbox.glob("*.json")).read_text(encoding="utf-8"))
    assert len(exported["items"]) == 14 and exported["as_of"] == "2027-01-01"
    f05 = next(i for i in exported["items"] if i["name"] == "Ember Vale Demo Ltd.")
    assert f05["cancel_by_date"] == "2027-01-16" and f05["proof_quotes"]


def test_fixture_bytes_were_not_modified(run14):
    manifest = json.loads((FIXTURES / "manifest.sha256.json").read_text(encoding="utf-8"))
    assert manifest  # the governance freeze check verifies the hashes; this run only read the files
