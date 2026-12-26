"""T_XII_FIXTURE_F14 / T_SCAN_REVIEW / T_SCAN_FAIL / blank-scan: OCR terms need human confirmation (safeguard 1)."""

from datetime import date

import pytest

from cancelby_core.analysis import reminders
from cancelby_core.pipeline import state
from cancelby_core.web import views
from core_support import by_source, make_agent
from g2_support import fixture_bytes, oracle
import fixture_raster
from reader_support import F14_LINES, raster_pdf, scan_pdf


class FailingReader:
    """Reader stub whose OCR always times out (forced OCR timeout)."""

    mode = "local"

    def read(self, request, content, ocr_enabled):
        return ({"result": {"version": "1.0", "job": request["job"], "original_sha256": request["original_sha256"],
                            "reason": "timeout"}, "diagnostics": {"ocr_invocations": 1}}, True)


def _ingest(agent, data, name):
    tl = agent.timeline()
    agent.ingest(data, name, "upload", name, tl)
    state.recompute(agent, tl)


@pytest.fixture
def f14(tmp_path):
    agent = make_agent(tmp_path, ocr=True)
    _ingest(agent, fixture_bytes("F14"), "F14_scanned.pdf")
    item = by_source(agent, "F14")
    return agent, item["id"], views.item_detail(agent, item["id"])["artifact_sha256"]


def test_T_SCAN_REVIEW_no_date_before_confirmation(f14):
    agent, item_id, _ = f14
    result = agent.items.item(item_id)["result"]
    assert (result["date"], result["deadline"], result["evidence"]) == (None, "unresolved", "unchecked")
    assert reminders.is_eligible(result) is False


def test_T_XII_FIXTURE_F14_confirmed_scan_matches_oracle(f14):
    agent, item_id, sha = f14
    state.confirm_review(agent, item_id, sha)
    result, expected = agent.items.item(item_id)["result"], oracle("F14")
    assert (result["evidence"], result["deadline"], result["date"]) == ("verified", "calculated", "2027-03-31")
    assert result["rule_ids"] == expected["fields"]["rule_ids"]
    for key in ("company", "renewal_date", "notice_value", "notice_unit", "ocr_invocations", "review_confirmed",
                "days_remaining"):
        assert result["fields"][key] == expected["fields"][key], key


def test_T_XII_FIXTURE_F14_quotes_verified_with_page_boxes(f14):
    agent, item_id, sha = f14
    state.confirm_review(agent, item_id, sha)
    detail = views.item_detail(agent, item_id)
    verified = {c["quote"]: c for c in detail["claims"] if c["status"] == "verified"}
    for quote in oracle("F14")["quotes"]:
        assert quote in verified
        assert len(verified[quote]["locator"]["box"]) == 4
    assert {r["review"] for r in detail["verified_records"]} == {"image_confirmed"}


def test_T_SCAN_REVIEW_revocation_removes_the_date(f14):
    agent, item_id, sha = f14
    state.confirm_review(agent, item_id, sha)
    state.confirm_review(agent, item_id, sha, confirm=False)
    assert agent.items.item(item_id)["result"]["date"] is None


def test_T_SCAN_REVIEW_confirmation_bound_to_exact_artifact_hash(f14):
    agent, item_id, _ = f14
    with pytest.raises(ValueError):
        state.confirm_review(agent, item_id, "0" * 64)
    assert agent.items.item(item_id)["result"]["date"] is None


def test_T_SCAN_REVIEW_changed_scan_needs_its_own_confirmation(f14):
    agent, item_id, sha = f14
    state.confirm_review(agent, item_id, sha)
    altered = [line.replace("2027-04-30", "2027-04-20") for line in F14_LINES]
    _ingest(agent, scan_pdf(altered), "F14_altered.pdf")
    changed = by_source(agent, "F14_altered")["result"]
    assert (changed["date"], changed["fields"]["review_required"]) == (None, True)
    assert agent.items.item(item_id)["result"]["date"] == "2027-03-31"


def test_T_SCAN_FAIL_degraded_scan_is_unreadable(tmp_path):
    agent = make_agent(tmp_path, ocr=True)
    raster = bytearray(fixture_raster.render_lines(F14_LINES))
    stride = (fixture_raster.PAGE_WIDTH_PX + 7) // 8
    for index in range(250 * stride, 300 * stride, 5):
        raster[index] ^= 0x5A
    _ingest(agent, raster_pdf(bytes(raster)), "F14_degraded.pdf")
    result = by_source(agent, "F14_degraded")["result"]
    assert (result["evidence"], result["date"]) == ("unreadable", None)
    assert result["error"] == "low_confidence" and reminders.is_eligible(result) is False


def test_T_SCAN_FAIL_forced_ocr_timeout_blocks_verification(tmp_path):
    agent = make_agent(tmp_path, ocr=True, reader=FailingReader())
    _ingest(agent, fixture_bytes("F14"), "F14_scanned.pdf")
    result = by_source(agent, "F14")["result"]
    assert (result["evidence"], result["deadline"], result["error"], result["date"]) == \
        ("unreadable", "unresolved", "timeout", None)


def test_F14_baseline_profile_with_ocr_off_is_unreadable(tmp_path):
    agent = make_agent(tmp_path, ocr=False)
    _ingest(agent, fixture_bytes("F14"), "F14_scanned.pdf")
    result = by_source(agent, "F14")["result"]
    assert (result["evidence"], result["deadline"], result["error"]) == ("unreadable", "unresolved", "unsupported")
    assert agent.reader.calls == 1


@pytest.mark.parametrize("ocr", [True, False])
def test_blank_scan_variant_is_unreadable(tmp_path, ocr):
    agent = make_agent(tmp_path, ocr=ocr)
    _ingest(agent, fixture_bytes("F14_blank_variant"), "F14_blank_variant.pdf")
    result = by_source(agent, "F14_blank")["result"]
    assert (result["evidence"], result["deadline"], result["error"], result["date"]) == \
        ("unreadable", "unresolved", "blank", None)
    assert oracle("F14_blank_variant") == {"evidence": "unreadable", "deadline": "unresolved"}


def test_confirmed_f14_enters_reminder_projection(f14):
    agent, item_id, sha = f14
    state.confirm_review(agent, item_id, sha)
    projection = state.projection(agent, date(2027, 3, 25))
    assert [(i["item"], i["deadline"], i["operation"]) for i in projection["items"]] == \
        [(item_id, "2027-03-31", "evaluate")]
