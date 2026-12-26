"""Load fixture definitions (document text, kind and oracle) from the public specification.

F01-F14 come from spec/public_spec.json `fixtures`; WS01 and the F14 blank variant come from its
`fixtures_outside_counted_set`. Nothing here alters fixture text.
"""

import json
from pathlib import Path

SPEC_PATH = "spec/public_spec.json"
AS_OF = "2027-01-01"
ORIGINAL_IDS = tuple(f"F{n:02d}" for n in range(1, 15))
OUTSIDE_IDS = ("WS01", "F14_blank_variant")

_KINDS = {
    "text": (".txt", "text/plain"),
    "email": (".eml", "message/rfc822"),
    "text_pdf": (".pdf", "application/pdf"),
    "image_pdf": (".pdf", "application/pdf"),
    "blank_pdf": (".pdf", "application/pdf"),
}
_OPTIONAL = ("as_of", "oracle_label", "purpose")


def check_kind(fixture_id, entry):
    """Reject an unknown kind or a filename/media type that disagrees with it."""
    if entry["kind"] not in _KINDS:
        raise ValueError(f"{fixture_id}: unrecognised fixture kind {entry['kind']}")
    suffix, media = _KINDS[entry["kind"]]
    if not entry["file"].endswith(suffix) or entry["media_type"] != media:
        raise ValueError(f"{fixture_id}: file/media type do not match kind {entry['kind']}")
    if not entry["file"].startswith(fixture_id.split("_")[0] + "_"):
        raise ValueError(f"{fixture_id}: filename {entry['file']} does not carry its ID")


def parse_entry(fixture_id, file_set, entry):
    """Turn one spec fixture entry into a definition dict."""
    check_kind(fixture_id, entry)
    definition = {"id": fixture_id, "set": file_set, "file": entry["file"], "kind": entry["kind"],
                  "media_type": entry["media_type"], "text": entry.get("text", ""), "oracle": entry["oracle"]}
    definition.update({key: entry[key] for key in _OPTIONAL if key in entry})
    return definition


def load_spec(spec_path):
    """Parsed public specification."""
    return json.loads(Path(spec_path).read_text(encoding="utf-8"))


def load_originals(spec_path):
    """Return the 14 counted original fixture definitions in ID order."""
    fixtures = load_spec(spec_path)["fixtures"]
    if tuple(sorted(fixtures)) != ORIGINAL_IDS:
        raise ValueError(f"spec fixtures must be exactly F01-F14, found {sorted(fixtures)}")
    return [parse_entry(fid, "original", fixtures[fid]) for fid in ORIGINAL_IDS]


def load_outside(spec_path):
    """Return WS01 and the F14 blank variant definitions (kept outside the counted set)."""
    outside = load_spec(spec_path)["fixtures_outside_counted_set"]
    if tuple(outside) != OUTSIDE_IDS:
        raise ValueError(f"spec outside fixtures must be exactly {OUTSIDE_IDS}, found {tuple(outside)}")
    return [parse_entry(fid, "outside_kg", outside[fid]) for fid in OUTSIDE_IDS]
