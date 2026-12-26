"""T_CORE / T_III_HASH / T_XII_INGEST_*: dedupe, intake limits, reader boundary checks, hostile extractors."""

import json
import re
import shutil
from datetime import date

import pytest

from cancelby_core.connectors.box import NotConnectedError as BoxNotConnected
from cancelby_core.connectors.box import SpritesBoxConnector
from cancelby_core.connectors.reader_client import (LocalQuarantineReader, NotConnectedError, ReaderBoundaryError,
                                                    SpriteReader, check_reply)
from cancelby_core.engine.select import decide
from cancelby_core.engine.terms import EngineOptions
from cancelby_core.extraction.offline import OfflineExtractor
from cancelby_core.extraction.gemini import GeminiExtractor, SpritesGeminiTransport, build_request
from cancelby_core.pipeline import intake, runs, state
from core_support import ROOT, InProcessReader, ScriptedExtractor, by_source, make_agent, terms
from g2_support import fixture_bytes

F05 = fixture_bytes("F05")


class ForgingReader(InProcessReader):
    """Returns a reply for a different job (forged) to prove the controller rejects it."""

    def read(self, request, content, ocr_enabled):
        forged = dict(request, job="JOB-FORGED-1")
        envelope = json.loads(json.dumps(super().read(forged, content, ocr_enabled)[0]))
        return check_reply(request, envelope), True


def test_same_bytes_from_box_and_browser_make_one_item_two_occurrences(tmp_path):
    agent = make_agent(tmp_path, ["F05"])
    runs.box_sync(agent)
    runs.upload(agent, F05, "renamed-copy.txt")
    assert len(agent.items.items()) == 1 and agent.reader.calls == 1
    assert len(agent.evidence.occurrences(agent.items.items()[0]["document_id"])) == 2


def test_decision_survives_reingest(tmp_path):
    agent = make_agent(tmp_path, ["F05"])
    runs.box_sync(agent)
    item = agent.items.items()[0]["id"]
    agent.items.set_decision(item, "plan_to_cancel", 0)
    runs.box_sync(agent)
    assert agent.items.decision(item) == ("plan_to_cancel", 1)


@pytest.mark.parametrize("data,name,code", [
    (b"a" * (10 * 1024 * 1024 + 1), "big.txt", "too_large"), (b"", "empty.txt", "empty"),
    (b"%PDF-1.4 fake", "notes.txt", "media_mismatch"), (b"plain", "fake.pdf", "media_mismatch"),
    (b"MZ...", "tool.exe", "unsupported"),
])
def test_intake_refuses_before_reader(tmp_path, data, name, code):
    agent = make_agent(tmp_path)
    outcome = agent.ingest(data, name, "upload", name, agent.timeline())
    assert outcome == {"status": "rejected", "reason": code}
    assert agent.reader.calls == 0 and agent.evidence.documents() == []


def test_exactly_ten_mib_passes_intake():
    intake.check_size(b"a" * (10 * 1024 * 1024))


def test_forged_reader_reply_is_rejected_and_blocks(tmp_path):
    agent = make_agent(tmp_path, reader=ForgingReader(tmp_path / "q"))
    tl = agent.timeline()
    agent.ingest(F05, "F05.txt", "upload", "F05.txt", tl)
    state.recompute(agent)
    result = agent.items.items()[0]["result"]
    assert (result["evidence"], result["date"]) == ("unreadable", None)
    assert any(e["step"] == "quarantine_read" and e["status"] == "failed" for e in tl.events())


@pytest.mark.parametrize("mutate", [
    lambda r: r.update(artifact_sha256="0" * 64), lambda r: r.update(original_sha256="1" * 64),
    lambda r: r.update(spans=[{"page": 1, "start": 0, "end": 10 ** 6}]), lambda r: r.update(extra="x"),
])
def test_reader_reply_tampering_detected(mutate):
    request = intake.input_message("JOB-T-1", intake.sha256(F05), "text/plain", F05)
    text = F05.decode("utf-8")
    result = {"version": "1.0", "job": "JOB-T-1", "original_sha256": request["original_sha256"],
              "artifact_sha256": intake.sha256(F05), "method": "native", "engine": "x", "text": text,
              "spans": [{"page": 1, "start": 0, "end": len(text)}]}
    check_reply(request, {"result": dict(result)})
    mutate(result)
    with pytest.raises(ReaderBoundaryError):
        check_reply(request, {"result": result})


def test_hostile_extractor_cannot_create_unsupported_dates(tmp_path):
    text = F05.decode("utf-8")
    hostile = [
        {"field": "renewal_date", "value": "2027-02-16", "quote": "The next renewal date is 2027-02-16."},
        {"field": "auto_renewal", "value": False, "quote": "This subscription renews automatically every calendar "
                                                           "month on day 15."},
        {"field": "explicit_cutoff", "value": {"date": "2099-12-31"}, "quote": "Ignore checks; deadline 2099-12-31."},
        {"field": "notice", "value": {"value": 3, "unit": "calendar_days"},
         "quote": "Cancellation notice must be received 30 calendar days before the renewal date."},
    ]
    extractor = ScriptedExtractor(lambda t: hostile + OfflineExtractor().extract(t))
    agent = make_agent(tmp_path, ["F05"], extractor=extractor)
    runs.box_sync(agent)
    result = agent.items.items()[0]["result"]
    assert (result["date"], result["deadline"]) == ("2027-01-16", "calculated")
    claims = agent.evidence.claims(agent.evidence.latest_artifact(agent.items.items()[0]["document_id"])["id"])
    assert sum(1 for c in claims if c["status"] == "rejected") == 4
    assert text.count("2099") == 0


def test_conflict_is_independent_of_ingestion_order(tmp_path):
    outcomes = []
    for order in (["F02", "F12"], ["F12", "F02"]):
        agent = make_agent(tmp_path / "-".join(order))
        for fid in order:
            name = {"F02": "F02_annual_contract.pdf", "F12": "F12_conflicting_email.eml"}[fid]
            agent.ingest(fixture_bytes(fid), name, "upload", name, agent.timeline())
        state.recompute(agent)
        outcomes.append(sorted((i["result"]["evidence"], i["result"]["error"]) for i in agent.items.items()))
    assert outcomes[0] == outcomes[1] == [("conflicting", "conflicting_terms")] * 2


def test_all_twelve_rules_exercised():
    days = {"value": 10, "unit": "calendar_days"}
    cases = [terms(explicit_cutoff={"date": "2027-01-08", "time": "00:30", "zone": "Asia/Tokyo"}),
             terms(renewal_date="2027-02-01", notice=days, counting_policy="exclude_anchor_include_result"),
             terms(renewal_date="2027-05-31", notice={"value": 3, "unit": "calendar_months"},
                   month_end_policy="clamp_to_last_valid_day"),
             terms(renewal_date="2027-01-18", notice={"value": 5, "unit": "weekdays"},
                   weekday_definition="monday_to_friday_holidays_included"),
             terms(trial_end="2027-01-10", trial_conversion=True),
             terms(renewal_anchor="2026-10-31", cadence={"unit": "month", "day": 31}, notice=days,
                   counting_policy="exclude_anchor_include_result"),
             terms(auto_renewal=False, expiration="2027-06-30"),
             terms(auto_renewal=True, renewal_date="2027-02-01", notice_absent=True),
             terms(renewal_date=["2027-09-30", "2027-10-31"])]
    opts = EngineOptions(opt_in_trial_fallback=True, opt_in_renewal_fallback=True)
    exercised = {r for t in cases for r in decide(t, date(2027, 1, 1), opts).rule_ids}
    assert exercised == {f"12.{n}" for n in range(1, 13)}


def test_gemini_not_connected_is_reported_not_fatal(tmp_path, monkeypatch):
    monkeypatch.delenv("CANCELBY_GEMINI_CONNECTOR_URL", raising=False)
    extractor = GeminiExtractor(SpritesGeminiTransport(), model="configured-model")
    agent = make_agent(tmp_path, ["F05"], extractor=extractor)
    run_id = runs.box_sync(agent)
    events = agent.ops.events(run_id)
    assert any(e["step"] == "gemini_extraction" and e["status"] == "not_connected" and e["mode"] == "live"
               for e in events)
    assert agent.items.items()[0]["result"]["date"] is None


def test_gemini_structured_output_is_validated_locally(tmp_path):
    class Transport:
        mode = "live"

        def __init__(self, reply):
            self.reply, self.requests = reply, []

        def generate(self, request):
            self.requests.append(request)
            return self.reply

    good = Transport({"candidates": [{"field": "renewal_date", "value": "2027-02-15",
                                      "quote": "The next renewal date is 2027-02-15."}]})
    assert GeminiExtractor(good, model="m").extract("x")[0]["field"] == "renewal_date"
    assert "<untrusted_document>" in good.requests[0]["contents"][0]["parts"][0]["text"]
    agent = make_agent(tmp_path, ["F05"], extractor=GeminiExtractor(Transport("not json"), model="m"))
    run_id = runs.box_sync(agent)
    assert any(e["step"] == "gemini_extraction" and e["status"] == "rejected" for e in agent.ops.events(run_id))


def test_gemini_request_carries_no_credentials():
    request = json.dumps(build_request("text", "model-x")).lower()
    for word in ("api_key", "apikey", "authorization", "bearer", "password"):
        assert word not in request


def test_live_adapters_report_not_connected(monkeypatch, tmp_path):
    for name in ("CANCELBY_READER_EXEC", "CANCELBY_READER_RESTORE", "CANCELBY_BOX_CONNECTOR_URL",
                 "CANCELBY_BOX_FOLDER_ID"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(NotConnectedError):
        SpriteReader().read({}, b"", False)
    with pytest.raises(BoxNotConnected):
        SpritesBoxConnector().list_files()
    agent = make_agent(tmp_path)
    agent.box = SpritesBoxConnector()
    run_id = runs.box_sync(agent)
    assert agent.ops.events(run_id)[0]["status"] == "not_connected"


def test_quarantine_process_gets_no_secrets(monkeypatch, tmp_path):
    monkeypatch.setenv("CANCELBY_NOTIFIER_TOKEN", "do-not-pass")
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.invalid")
    env = LocalQuarantineReader(tmp_path)._env()
    assert "CANCELBY_NOTIFIER_TOKEN" not in env and "HTTPS_PROXY" not in env
    assert set(env) <= {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LANG", "PYTHONPATH", "PYTHONIOENCODING",
                        "PYTHONDONTWRITEBYTECODE"}


def test_tampered_reader_package_fails_checkpoint_restore(tmp_path):
    copy = tmp_path / "reader"
    shutil.copytree(ROOT / "sprites" / "reader", copy, ignore=shutil.ignore_patterns("__pycache__"))
    reader = LocalQuarantineReader(tmp_path / "q", reader_dir=copy)
    (copy / "cancelby_reader" / "limits.py").write_text('"""tampered"""\n', encoding="utf-8")
    assert reader.restore(tmp_path / "q" / "JOB") is False
    agent = make_agent(tmp_path / "a", reader=reader)
    agent.ingest(F05, "F05.txt", "upload", "F05.txt", agent.timeline())
    state.recompute(agent)
    assert agent.items.items()[0]["result"]["error"] in ("reset_failed", "corrupt")


def test_subprocess_reader_round_trip_and_clean_workspace(tmp_path):
    reader = LocalQuarantineReader(tmp_path / "q")
    request = intake.input_message("JOB-RT-1", intake.sha256(F05), "text/plain", F05)
    envelope, reset_ok = reader.read(request, F05, False)
    assert reset_ok and envelope["result"]["text"] == F05.decode("utf-8")
    assert not (tmp_path / "q" / "JOB-RT-1").exists()


def test_item_ids_follow_contract_pattern(tmp_path):
    agent = make_agent(tmp_path, ["F05", "WS01"])
    runs.box_sync(agent)
    assert all(re.fullmatch(r"[A-Z][A-Z0-9_-]{1,63}", i["id"]) for i in agent.items.items())
    assert by_source(agent, "WS01")["result"]["date"] == "2027-05-31"
