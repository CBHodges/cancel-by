"""Item state: derived results, OCR review confirmations, decisions with history and user-entered values."""

import json

DECISIONS = ("not_decided", "plan_to_cancel", "keep")
USER_LABEL = "entered by you"


class ConcurrencyError(RuntimeError):
    """The caller's expected decision version is stale."""


class ItemStore:
    """Items and the user-owned axes that the engine never overwrites."""

    def __init__(self, db, clock):
        self.db = db
        self.clock = clock

    def put_item(self, item_id, document_id, subscription_id, company, result, record_sha256):
        """Upsert the derived result for an item; decisions and user values are untouched."""
        self.db.execute(
            "INSERT INTO items(id, document_id, subscription_id, company, result_json, record_sha256, updated_at) "
            "VALUES (?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET subscription_id=excluded.subscription_id, "
            "company=excluded.company, result_json=excluded.result_json, record_sha256=excluded.record_sha256, "
            "updated_at=excluded.updated_at",
            (item_id, document_id, subscription_id, company, json.dumps(result, sort_keys=True), record_sha256,
             self.clock.stamp()))

    def items(self):
        """All items with decoded results, in document order."""
        rows = self.db.query("SELECT * FROM items ORDER BY document_id")
        for row in rows:
            row["result"] = json.loads(row.pop("result_json"))
        return rows

    def item(self, item_id):
        """One item or None."""
        rows = [r for r in self.items() if r["id"] == item_id]
        return rows[0] if rows else None

    def record_review(self, item_id, artifact_sha256, action):
        """Append an OCR review action (confirm/revoke) bound to an exact artifact hash."""
        self.db.execute("INSERT INTO reviews(item_id, artifact_sha256, action, at) VALUES (?,?,?,?)",
                        (item_id, artifact_sha256, action, self.clock.stamp()))

    def review_confirmed(self, item_id, artifact_sha256):
        """True only when the latest review action for this exact artifact hash is a confirmation."""
        rows = self.db.query("SELECT action FROM reviews WHERE item_id=? AND artifact_sha256=? ORDER BY id DESC "
                             "LIMIT 1", (item_id, artifact_sha256))
        return bool(rows) and rows[0]["action"] == "confirm"

    def decision(self, item_id):
        """Current (decision, version); not_decided at version 0 when nothing was recorded."""
        rows = self.db.query("SELECT decision, version FROM decisions WHERE item_id=?", (item_id,))
        return (rows[0]["decision"], rows[0]["version"]) if rows else ("not_decided", 0)

    def set_decision(self, item_id, decision, expected_version, actor="owner"):
        """Optimistic-concurrency decision write with append-only history; returns the new version."""
        if decision not in DECISIONS:
            raise ValueError("unknown decision")
        with self.db.transaction():
            rows = self.db.conn.execute("SELECT version FROM decisions WHERE item_id=?", (item_id,)).fetchall()
            current = rows[0]["version"] if rows else 0
            if expected_version != current:
                raise ConcurrencyError(f"expected version {expected_version}, current {current}")
            new = current + 1
            self.db.conn.execute("INSERT INTO decisions(item_id, decision, version) VALUES (?,?,?) ON CONFLICT(item_id) "
                                 "DO UPDATE SET decision=excluded.decision, version=excluded.version",
                                 (item_id, decision, new))
            self.db.conn.execute("INSERT INTO decision_history(item_id, decision, version, actor, at) VALUES "
                                 "(?,?,?,?,?)", (item_id, decision, new, actor, self.clock.stamp()))
        return new

    def decision_history(self, item_id):
        """Append-only decision history (oldest first)."""
        return self.db.query("SELECT decision, version, actor, at FROM decision_history WHERE item_id=? "
                             "ORDER BY id", (item_id,))

    def add_user_value(self, item_id, field, value):
        """Store a manual value labelled 'entered by you'; it is never evidence and never feeds the engine."""
        self.db.execute("INSERT INTO user_values(item_id, field, value, source_label, at) VALUES (?,?,?,?,?)",
                        (item_id, field, value, USER_LABEL, self.clock.stamp()))

    def user_values(self, item_id):
        """Manual values for an item with their source label."""
        return self.db.query("SELECT field, value, source_label, at FROM user_values WHERE item_id=? ORDER BY id",
                             (item_id,))
