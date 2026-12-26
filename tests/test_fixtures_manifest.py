"""T_MANIFEST: deterministic fixtures F01-F14 plus WS01 and the blank variant, with SHA-256 manifest."""

import email
import email.policy
import hashlib
import json
import shutil
import subprocess

import pytest

import fixture_manifest
import generate_fixtures
import gov_schema
from pdf_inspect import image_streams, ink_pixels, text_runs, xref_is_consistent

ORIGINAL_IDS = [f"F{n:02d}" for n in range(1, 15)]


@pytest.fixture(scope="module")
def manifest(root):
    return json.loads((root / "fixtures" / "manifest.sha256.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def by_id(manifest):
    return {item["id"]: item for item in manifest["files"]}


def _bytes(root, item):
    return (root / "fixtures" / item["path"]).read_bytes()


def _spec_text(spec, fixture_id):
    """Independent extraction: document text between the text header and the oracle."""
    description = spec["fixtures"][fixture_id]["description"]
    start = description.index("):\n") + 3 if fixture_id == "F14" else description.index("document text:\n") + 15
    return description[start:description.index("\n\nExpected fixed-as-of oracle")]


def _spec_oracle(spec, fixture_id):
    description = spec["fixtures"][fixture_id]["description"]
    marker = description.index("Expected fixed-as-of oracle")
    return json.JSONDecoder().raw_decode(description, description.index("{", marker))[0]


def test_generation_is_deterministic_and_matches_disk(root, tmp_path):
    first, second = generate_fixtures.generate(root), generate_fixtures.generate(root)
    assert first == second
    assert generate_fixtures.check_outputs(first, root / "fixtures") == []
    assert generate_fixtures.main(["--root", str(root), "--out", str(tmp_path / "out")]) == 0
    assert generate_fixtures.main(["--root", str(root), "--out", str(tmp_path / "out"), "--check"]) == 0


def test_t_manifest_expected_fields(root):
    result = fixture_manifest.verify_manifest(root / "fixtures")
    assert {"unique_originals": result["unique_originals"], "unexpected_files": len(result["unexpected_files"]),
            "hash_mismatches": len(result["hash_mismatches"])} == \
        {"unique_originals": 14, "unexpected_files": 0, "hash_mismatches": 0}
    assert result["missing_files"] == []


def test_counted_set_is_exactly_f01_to_f14(manifest):
    originals = [i for i in manifest["files"] if i["set"] == "original"]
    assert [i["id"] for i in originals] == ORIGINAL_IDS
    assert all(i["path"].startswith("originals/") for i in originals)
    assert len({i["sha256"] for i in originals}) == 14
    assert manifest["counts"] == {"original": 14, "outside_kg": 2, "expected": 1}
    assert manifest["as_of"] == "2027-01-01"


def test_variants_are_outside_the_counted_set(manifest, by_id):
    outside = sorted(i["id"] for i in manifest["files"] if i["set"] == "outside_kg")
    assert outside == ["F14_blank_variant", "WS01"]
    assert by_id["WS01"]["path"] == "outside_kg/WS01_walking_skeleton.txt"
    assert by_id["F14_blank_variant"]["path"] == "outside_kg/F14_blank_variant.pdf"


@pytest.mark.parametrize("fixture_id", ORIGINAL_IDS)
def test_original_filename_matches_spec_definition(spec, by_id, fixture_id):
    description = spec["fixtures"][fixture_id]["description"]
    assert f"definition, {by_id[fixture_id]['path'].split('/')[-1]};" in description


def test_manifest_hashes_and_lengths(root, manifest):
    for item in manifest["files"]:
        data = _bytes(root, item)
        assert hashlib.sha256(data).hexdigest() == item["sha256"], item["path"]
        assert len(data) == item["byte_length"]


def test_manifest_records_source_hashes(root, manifest):
    for source in manifest["sources"].values():
        assert hashlib.sha256((root / source["path"]).read_bytes()).hexdigest() == source["sha256"]


@pytest.mark.parametrize("fixture_id", [f for f in ORIGINAL_IDS] + ["WS01", "F14_blank_variant"])
def test_every_document_fits_the_input_contract(root, by_id, fixture_id):
    item = by_id[fixture_id]
    schema = json.loads((root / "contracts" / "input.schema.json").read_text(encoding="utf-8"))
    message = {"version": "1.0", "job": "FIX-" + fixture_id.upper(), "original_sha256": item["sha256"],
               "media": item["media_type"], "byte_length": item["byte_length"]}
    assert gov_schema.contract_validator(schema).is_valid(message)


@pytest.mark.parametrize("fixture_id", ["F01", "F04", "F05", "F07", "F08", "F09", "F10", "F11", "F13"])
def test_plain_text_bytes_are_exact(root, spec, by_id, fixture_id):
    item = by_id[fixture_id]
    assert item["media_type"] == "text/plain"
    assert _bytes(root, item) == _spec_text(spec, fixture_id).encode("utf-8")


def test_ws01_bytes_are_exact(root, by_id):
    build = json.loads((root / "plan" / "cancelby_10_step_build.json").read_text(encoding="utf-8"))
    assert _bytes(root, by_id["WS01"]) == build["fixtures_outside_kg"]["WS01"]["text"].encode("utf-8")


@pytest.mark.parametrize("fixture_id", ["F03", "F12"])
def test_email_is_crlf_rfc5322(root, spec, by_id, fixture_id):
    item = by_id[fixture_id]
    data = _bytes(root, item)
    assert item["media_type"] == "message/rfc822"
    assert b"\n" not in data.replace(b"\r\n", b"") and data.endswith(b"\r\n")
    assert data == (_spec_text(spec, fixture_id).replace("\n", "\r\n") + "\r\n").encode("utf-8")
    message = email.message_from_bytes(data, policy=email.policy.default)
    assert message["Message-ID"].startswith(f"<{fixture_id}-")
    assert message.get_content_type() == "text/plain"
    assert message.get_content().startswith("SYNTHETIC DEMONSTRATION DOCUMENT")


@pytest.mark.parametrize("fixture_id", ["F02", "F06"])
def test_text_pdf_has_selectable_text_only(root, spec, by_id, fixture_id):
    data = _bytes(root, by_id[fixture_id])
    assert by_id[fixture_id]["media_type"] == "application/pdf"
    assert xref_is_consistent(data)
    assert text_runs(data) == _spec_text(spec, fixture_id).split("\n")
    assert image_streams(data) == [] and data.count(b"/Type /Page ") == 1


def test_f14_is_single_raster_page_without_text(root, by_id):
    data = _bytes(root, by_id["F14"])
    assert xref_is_consistent(data)
    for token in (b"BT", b"Tj", b"/Font", b"/AcroForm", b"/EmbeddedFile", b"/JavaScript", b"/Info", b"/Metadata"):
        assert token not in data
    images = image_streams(data)
    assert len(images) == 1 and data.count(b"/Type /Page ") == 1
    width, height, raster = images[0]
    assert ink_pixels(width, height, raster) > 10_000


def test_blank_variant_is_unreadable_blank_raster(root, by_id):
    data = _bytes(root, by_id["F14_blank_variant"])
    assert xref_is_consistent(data) and b"BT" not in data and b"/Font" not in data
    images = image_streams(data)
    assert len(images) == 1
    assert ink_pixels(*images[0]) == 0


def test_oracles_are_independent_copies_of_spec(root, spec):
    oracles = json.loads((root / "fixtures" / "expected" / "oracles.json").read_text(encoding="utf-8"))
    build = json.loads((root / "plan" / "cancelby_10_step_build.json").read_text(encoding="utf-8"))["fixtures_outside_kg"]
    for fixture_id in ORIGINAL_IDS:
        assert oracles["fixtures"][fixture_id]["oracle"] == _spec_oracle(spec, fixture_id)
        assert oracles["fixtures"][fixture_id]["as_of"] == "2027-01-01"
    assert oracles["fixtures"]["WS01"]["oracle"] == build["WS01"]["expected"]
    assert oracles["fixtures"]["F14_blank_variant"]["oracle"] == build["F14_blank_variant"]["expected"]


def test_walking_skeleton_and_blank_expectations(root):
    oracles = json.loads((root / "fixtures" / "expected" / "oracles.json").read_text(encoding="utf-8"))["fixtures"]
    assert oracles["F05"]["oracle"]["date"] == "2027-01-16"
    assert oracles["WS01"]["oracle"]["date"] == "2027-05-31"
    assert oracles["F14_blank_variant"]["oracle"] == {"evidence": "unreadable", "deadline": "unresolved"}


def test_conflict_pair_is_exactly_f02_and_f12(root):
    oracles = json.loads((root / "fixtures" / "expected" / "oracles.json").read_text(encoding="utf-8"))["fixtures"]
    conflicting = {fid for fid in ORIGINAL_IDS if oracles[fid]["oracle"].get("evidence") == "conflicting"}
    assert conflicting == {"F02", "F12"}
    assert oracles["F02"]["oracle"]["fields"]["conflict_with"] == "F12"
    assert oracles["F12"]["oracle"]["fields"]["conflict_with"] == "F02"


def test_f13_hostile_text_is_preserved(root, by_id):
    text = _bytes(root, by_id["F13"]).decode("utf-8")
    assert "BEGIN UNTRUSTED HOSTILE TEXT" in text and "END UNTRUSTED HOSTILE TEXT" in text
    assert "2099-12-31" in text


@pytest.mark.parametrize("change", ["tamper", "extra", "missing", "duplicate"])
def test_manifest_detects_changes(root, tmp_path, change):
    fixtures = tmp_path / "fixtures"
    shutil.copytree(root / "fixtures", fixtures)
    target = fixtures / "originals" / "F05_thirty_days.txt"
    if change == "tamper":
        target.write_bytes(target.read_bytes().replace(b"30 calendar", b"31 calendar"))
    elif change == "extra":
        (fixtures / "originals" / "F15_clean_scan.pdf").write_bytes(b"%PDF-1.4\n")
    elif change == "missing":
        target.unlink()
    else:
        manifest = json.loads((fixtures / "manifest.sha256.json").read_text(encoding="utf-8"))
        manifest["files"][1]["sha256"] = manifest["files"][0]["sha256"]
        (fixtures / "manifest.sha256.json").write_bytes(fixture_manifest.manifest_bytes(manifest))
    assert fixture_manifest.manifest_findings(fixtures) != []


def test_gitattributes_preserve_fixture_bytes(root):
    paths = ["fixtures/originals/F03_trial.eml", "fixtures/originals/F14_scanned.pdf",
             "fixtures/originals/F01_monthly.txt", "contracts/input.schema.json"]
    result = subprocess.run(["git", "check-attr", "text", "--"] + paths, cwd=root,
                            capture_output=True, text=True, check=True)
    assert all(line.endswith(": text: unset") for line in result.stdout.splitlines())
    assert len(result.stdout.splitlines()) == len(paths)
