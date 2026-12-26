"""Parse fixture definitions (document text, format and oracle) from the controlling spec files.

F01-F14 come from plan/CancelBy.R3.json `fixtures`; WS01 and the F14 blank variant come from
plan/cancelby_10_step_build.json `fixtures_outside_kg`. Nothing here alters fixture text.
"""

import json
import re
from pathlib import Path

AS_OF = "2027-01-01"
ORIGINAL_IDS = tuple(f"F{n:02d}" for n in range(1, 15))
OUTSIDE_IDS = ("WS01", "F14_blank_variant")

_DESCRIPTION = re.compile(
    r"^One physical synthetic document definition, (?P<file>[A-Za-z0-9_.-]+); "
    r"format: (?P<format>.*?)\. No file has been created.*?"
    r"Complete synthetic (?:document text|visible raster-image text \([^)]*\)):\n"
    r"(?P<text>.*?)\n\nExpected fixed-as-of oracle \((?P<label>[^)]*)\): "
    r"(?P<oracle>\{.*\})\.?\s*$",
    re.DOTALL,
)

_KINDS = (
    (".txt", "UTF-8 plain text", "text", "text/plain"),
    (".eml", "RFC 5322 email; CRLF serialization", "email", "message/rfc822"),
    (".pdf", "text-based PDF with selectable text", "text_pdf", "application/pdf"),
    (".pdf", "containing one raster image only", "image_pdf", "application/pdf"),
)


def classify(filename, fmt):
    """Map a filename and format phrase to (kind, media type); unknown formats are errors."""
    for suffix, phrase, kind, media in _KINDS:
        if filename.endswith(suffix) and phrase in fmt:
            return kind, media
    raise ValueError(f"unrecognised fixture format for {filename}: {fmt}")


def parse_original(fixture_id, entry):
    """Parse one KG fixture entry into a definition dict."""
    match = _DESCRIPTION.match(entry["description"])
    if match is None:
        raise ValueError(f"{fixture_id}: description does not match the fixture definition layout")
    kind, media = classify(match["file"], match["format"])
    if not match["file"].startswith(fixture_id + "_"):
        raise ValueError(f"{fixture_id}: filename {match['file']} does not carry its ID")
    return {
        "id": fixture_id, "set": "original", "file": match["file"], "format": match["format"],
        "kind": kind, "media_type": media, "text": match["text"], "scenarios": entry["scenarios"],
        "oracle_label": match["label"], "oracle": json.loads(match["oracle"]),
    }


def load_originals(kg_path):
    """Return the 14 counted original fixture definitions in ID order."""
    kg = json.loads(Path(kg_path).read_text(encoding="utf-8"))
    fixtures = kg["fixtures"]
    if tuple(sorted(fixtures)) != ORIGINAL_IDS:
        raise ValueError(f"KG fixtures must be exactly F01-F14, found {sorted(fixtures)}")
    return [parse_original(fid, fixtures[fid]) for fid in ORIGINAL_IDS]


def load_outside(build_path):
    """Return WS01 and the F14 blank variant definitions (kept outside the counted set)."""
    build = json.loads(Path(build_path).read_text(encoding="utf-8"))["fixtures_outside_kg"]
    ws01, blank = build["WS01"], build["F14_blank_variant"]
    ws_kind, ws_media = classify(ws01["file"], ws01["format"])
    return [
        {"id": "WS01", "set": "outside_kg", "file": ws01["file"], "format": ws01["format"],
         "kind": ws_kind, "media_type": ws_media, "text": ws01["text"],
         "as_of": ws01["as_of"], "oracle": ws01["expected"]},
        {"id": "F14_blank_variant", "set": "outside_kg", "file": blank["file"],
         "format": "one-page image-only PDF, blank raster, no text layer", "kind": "blank_pdf",
         "media_type": "application/pdf", "text": "", "purpose": blank["purpose"],
         "oracle": blank["expected"]},
    ]
