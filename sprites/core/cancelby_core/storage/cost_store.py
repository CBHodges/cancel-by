"""Stored price candidates per document, keyed by the artifact and extractor version they came from."""

import json


class CostStore:
    """Rows in `costs`: one per document; replaced when the artifact or the price extractor changes."""

    def __init__(self, db, clock):
        self.db = db
        self.clock = clock

    def all(self):
        """{document_id: {artifact_id, version, candidates}} for every stored cost record."""
        rows = self.db.query("SELECT document_id, artifact_id, version, candidates_json FROM costs")
        return {r["document_id"]: {"artifact_id": r["artifact_id"], "version": r["version"],
                                   "candidates": json.loads(r["candidates_json"])} for r in rows}

    def put(self, document_id, artifact_id, version, candidates):
        """Upsert the extracted candidates for a document (never touches decisions or results)."""
        self.db.execute(
            "INSERT INTO costs(document_id, artifact_id, version, candidates_json, updated_at) VALUES (?,?,?,?,?) "
            "ON CONFLICT(document_id) DO UPDATE SET artifact_id=excluded.artifact_id, version=excluded.version, "
            "candidates_json=excluded.candidates_json, updated_at=excluded.updated_at",
            (document_id, artifact_id, version, json.dumps(candidates, sort_keys=True), self.clock.stamp()))
