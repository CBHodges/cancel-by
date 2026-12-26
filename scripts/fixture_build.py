"""Materialize fixture definitions into exact document bytes plus the independent oracle file."""

import json

import fixture_pdf
import fixture_raster
from fixture_spec import AS_OF, load_originals, load_outside

ORIGINALS_DIR = "originals"
OUTSIDE_DIR = "outside_kg"
ORACLES_PATH = "expected/oracles.json"


def document_bytes(definition):
    """Return the exact bytes for one fixture definition."""
    kind, text = definition["kind"], definition["text"]
    if kind == "text":
        return text.encode("utf-8")
    if kind == "email":
        return (text.replace("\n", "\r\n") + "\r\n").encode("utf-8")
    if kind == "text_pdf":
        return fixture_pdf.text_pdf(text.split("\n"))
    if kind == "image_pdf":
        page = fixture_raster.render_lines(text.split("\n"))
    elif kind == "blank_pdf":
        page, _ = fixture_raster.blank_page()
    else:
        raise ValueError(f"unknown fixture kind {kind}")
    encoded = fixture_raster.run_length_encode(bytes(page))
    return fixture_pdf.image_pdf(encoded, fixture_raster.PAGE_WIDTH_PX, fixture_raster.PAGE_HEIGHT_PX)


def relative_path(definition):
    """Path of a fixture inside the fixtures directory (originals and variants kept apart)."""
    folder = ORIGINALS_DIR if definition["set"] == "original" else OUTSIDE_DIR
    return f"{folder}/{definition['file']}"


def oracle_record(definition):
    """Expected-result record for one fixture, copied verbatim from its source."""
    record = {"set": definition["set"], "file": relative_path(definition),
              "as_of": definition.get("as_of", AS_OF), "oracle": definition["oracle"]}
    if "oracle_label" in definition:
        record["oracle_label"] = definition["oracle_label"]
    if "purpose" in definition:
        record["purpose"] = definition["purpose"]
    return record


def load_definitions(kg_path, build_path):
    """All fixture definitions: the 14 counted originals first, then outside-KG fixtures."""
    return load_originals(kg_path) + load_outside(build_path)


def build_outputs(definitions):
    """Return {relative path: bytes} for every document plus the oracle file."""
    outputs = {relative_path(d): document_bytes(d) for d in definitions}
    oracles = {"as_of": AS_OF, "fixtures": {d["id"]: oracle_record(d) for d in definitions}}
    text = json.dumps(oracles, indent=2, ensure_ascii=False) + "\n"
    outputs[ORACLES_PATH] = text.encode("utf-8")
    return outputs
