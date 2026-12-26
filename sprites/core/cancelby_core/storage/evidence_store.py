"""Evidence records: documents (byte identity), occurrences, reader artifacts and verified/rejected claims."""

import json


class EvidenceStore:
    """Graph-first evidence tables: each claim links to an artifact, which links to a document."""

    def __init__(self, db, clock):
        self.db = db
        self.clock = clock

    def document_by_sha(self, sha):
        """Document row for original bytes, or None."""
        rows = self.db.query("SELECT * FROM documents WHERE original_sha256=?", (sha,))
        return rows[0] if rows else None

    def add_document(self, sha, media, length):
        """Insert a document once per original SHA-256; returns (document_id, created)."""
        existing = self.document_by_sha(sha)
        if existing:
            return existing["id"], False
        cur = self.db.execute("INSERT INTO documents(original_sha256, media, byte_length, first_seen) "
                              "VALUES (?,?,?,?)", (sha, media, length, self.clock.stamp()))
        return cur.lastrowid, True

    def add_occurrence(self, document_id, source, source_ref, filename):
        """Record where bytes were seen; repeated identical occurrences are idempotent."""
        self.db.execute("INSERT OR IGNORE INTO occurrences(document_id, source, source_ref, filename, received_at) "
                        "VALUES (?,?,?,?,?)", (document_id, source, source_ref, filename, self.clock.stamp()))

    def occurrences(self, document_id):
        """All occurrences for a document."""
        return self.db.query("SELECT * FROM occurrences WHERE document_id=? ORDER BY id", (document_id,))

    def add_artifact(self, document_id, job, envelope, reset_ok):
        """Store a reader envelope (reader or failure contract) for a document; returns artifact id."""
        result, diag = envelope["result"], envelope.get("diagnostics", {})
        ok = "text" in result
        cur = self.db.execute(
            "INSERT INTO artifacts(document_id, job, status, reason, artifact_sha256, method, engine, text, "
            "spans_json, diagnostics_json, reset_ok, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (document_id, job, "ok" if ok else "failed", result.get("reason"), result.get("artifact_sha256"),
             result.get("method"), result.get("engine"), result.get("text"),
             json.dumps(result.get("spans")) if ok else None, json.dumps(diag), int(bool(reset_ok)),
             self.clock.stamp()))
        return cur.lastrowid

    def latest_artifact(self, document_id):
        """Most recent artifact for a document with decoded spans/diagnostics, or None."""
        rows = self.db.query("SELECT * FROM artifacts WHERE document_id=? ORDER BY id DESC LIMIT 1", (document_id,))
        if not rows:
            return None
        row = rows[0]
        row["spans"] = json.loads(row["spans_json"]) if row["spans_json"] else []
        row["diagnostics"] = json.loads(row["diagnostics_json"])
        return row

    def replace_claims(self, artifact_id, claims, extractor):
        """Store the full claim set for an artifact (verified and rejected), replacing earlier rows."""
        with self.db.transaction():
            self.db.conn.execute("DELETE FROM claims WHERE artifact_id=?", (artifact_id,))
            for pos, c in enumerate(claims):
                self.db.conn.execute(
                    "INSERT INTO claims(artifact_id, position, field, value_json, quote, status, error, start, end_, "
                    "utf16_start, utf16_end, locator_json, extractor) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (artifact_id, pos, c["field"] or "", json.dumps(c.get("value")), c.get("quote"), c["status"],
                     c.get("error"), c.get("start"), c.get("end"), c.get("utf16_start"), c.get("utf16_end"),
                     json.dumps(c.get("locator")) if c.get("locator") else None, extractor))

    def claims(self, artifact_id):
        """Claims for an artifact in extraction order, values decoded."""
        rows = self.db.query("SELECT * FROM claims WHERE artifact_id=? ORDER BY position", (artifact_id,))
        for row in rows:
            row["value"] = json.loads(row["value_json"])
            row["end"] = row.pop("end_")
            row["locator"] = json.loads(row["locator_json"]) if row["locator_json"] else None
        return rows

    def documents(self):
        """All documents in arrival order."""
        return self.db.query("SELECT * FROM documents ORDER BY id")
