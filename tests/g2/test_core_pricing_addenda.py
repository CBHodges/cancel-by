"""Synthetic pricing addenda: hash-pinned, clearly labelled, attached only to exact synthetic fixtures."""

import hashlib
import json
import shutil

import pytest

from cancelby_core.pricing import addenda, extract, summary
from core_support import FIXTURES

MANIFEST = json.loads((addenda.ADDENDA_DIR / addenda.MANIFEST).read_text(encoding="utf-8"))
FIXTURE_MANIFEST = json.loads((FIXTURES / "manifest.sha256.json").read_text(encoding="utf-8"))
FIXTURE_SHA = {f["id"]: f["sha256"] for f in FIXTURE_MANIFEST["files"]}
EXPECTED = {
    "F01": ("recurring", 1999, 23988), "F02": ("recurring", 24000, 288000), "F03": ("recurring", 24000, 288000),
    "F04": ("recurring", 4900, 58800), "F05": ("recurring", 12900, 154800), "F06": ("recurring", 15000, 180000),
    "F07": ("recurring", 1250, 15000), "F08": ("recurring", 10000, 120000), "F09": ("recurring", 7500, 90000),
    "F10": ("one_time", None, None), "F11": ("period_not_stated", None, None), "F14": ("recurring", 3000, 36000),
    "WS01": ("recurring", 20000, 240000)}


def _view(fixture_id):
    sha = FIXTURE_SHA[fixture_id]
    found = []
    for name, text in addenda.for_document(sha, ""):
        found += extract.candidates(text, name, "addendum")
    return summary.summarize(found)


def test_every_addendum_matches_its_own_hash_and_is_labelled_synthetic():
    assert len(MANIFEST["files"]) == len(EXPECTED)
    for entry in MANIFEST["files"]:
        data = (addenda.ADDENDA_DIR / entry["path"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == entry["sha256"] and len(data) == entry["byte_length"]
        text = data.decode("utf-8")
        assert text.startswith("SYNTHETIC PRICING ADDENDUM - NOT A REAL CONTRACT\n") and "\r" not in text
        assert "synthetic demonstration values" in text and "Demo Ltd." in entry["company"]


def test_addenda_attach_to_the_frozen_fixture_hashes():
    for entry in MANIFEST["files"]:
        assert entry["attaches_to_sha256"] == FIXTURE_SHA[entry["attaches_to"]]
        text = (addenda.ADDENDA_DIR / entry["path"]).read_text(encoding="utf-8")
        assert f"Subscription ID: {entry['subscription_id']}." in text and f"Company: {entry['company']}" in text
    assert MANIFEST["known_fixture_sha256"] == {k: v for k, v in FIXTURE_SHA.items() if k != "ORACLES"}


@pytest.mark.parametrize("fixture_id", sorted(EXPECTED))
def test_each_addendum_extracts_its_stated_price(fixture_id):
    status, monthly, annual = EXPECTED[fixture_id]
    view = _view(fixture_id)
    assert (view["status"], view["monthly_cents"], view["annual_cents"]) == (status, monthly, annual)
    assert view["quotes"] and view["quotes"][0]["source_kind"] == "addendum"


def test_demo_covers_every_cost_kind_and_has_unpriced_fixtures():
    views = {fid: _view(fid) for fid in sorted(FIXTURE_SHA) if fid != "ORACLES"}
    periods = {v["period"] for v in views.values()}
    assert {"monthly", "annual", "quarterly", "one_time", None} <= periods
    for fid in ("F12", "F13", "F14_blank_variant"):
        assert views[fid]["status"] == "not_stated" and views[fid]["headline"] == "Cost not stated"
    assert views["F10"]["one_time_cents"] == 500000 and views["F11"]["stated_text"] == "$99"


def test_distractor_amounts_in_addenda_are_ignored():
    assert len(extract.candidates(addenda.for_document(FIXTURE_SHA["F01"], "")[0][1], "x", "addendum")) == 1
    assert len(extract.candidates(addenda.for_document(FIXTURE_SHA["F05"], "")[0][1], "x", "addendum")) == 1


def test_frozen_fixtures_themselves_state_no_price():
    for entry in FIXTURE_MANIFEST["files"]:
        path = FIXTURES / entry["path"]
        if path.suffix in (".txt", ".eml"):
            assert extract.candidates(path.read_text(encoding="utf-8"), path.name) == []


def test_real_or_unknown_documents_never_get_an_addendum():
    real = "Company: Aster Lantern Demo Ltd.\nSubscription ID: ASTER-MONTHLY-01.\n"
    assert addenda.for_document("0" * 64, real) == []
    copy = "SYNTHETIC DEMONSTRATION DOCUMENT - NOT A REAL CONTRACT\n" + real
    assert [n for n, _ in addenda.for_document("1" * 64, copy)] == ["F01_pricing_addendum.txt"]
    assert addenda.for_document(FIXTURE_SHA["F12"], "") == []  # known fixture without its own addendum


def test_tampered_addendum_is_dropped(tmp_path):
    target = tmp_path / "addenda"
    shutil.copytree(addenda.ADDENDA_DIR, target)
    path = target / "F01_pricing_addendum.txt"
    path.write_text(path.read_text(encoding="utf-8").replace("$19.99", "$1.99"), encoding="utf-8", newline="\n")
    entries, _ = addenda.load(target)
    assert "F01_pricing_addendum.txt" not in {e["path"] for e in entries} and len(entries) == len(EXPECTED) - 1
    assert addenda.for_document(FIXTURE_SHA["F01"], "", directory=target) == []
    assert addenda.digest(target) != addenda.digest()
    assert addenda.load(tmp_path / "missing") == ((), frozenset())
