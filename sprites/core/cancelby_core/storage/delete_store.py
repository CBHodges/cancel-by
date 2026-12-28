"""Owner deletion records: remove one contract's rows in a single transaction and keep a tombstone by SHA-256."""

# Child-first order so foreign keys hold: document-owned rows, then rows keyed by item id, then the document.
BY_DOCUMENT = (
    "DELETE FROM claims WHERE artifact_id IN (SELECT id FROM artifacts WHERE document_id=?)",
    "DELETE FROM costs WHERE document_id=?",
    "DELETE FROM occurrences WHERE document_id=?",
    "DELETE FROM items WHERE document_id=?",
    "DELETE FROM artifacts WHERE document_id=?",
)
BY_ITEM = (
    "DELETE FROM reviews WHERE item_id=?",
    "DELETE FROM decisions WHERE item_id=?",
    "DELETE FROM decision_history WHERE item_id=?",
    "DELETE FROM user_values WHERE item_id=?",
    "DELETE FROM direction_overrides WHERE item_id=?",
)


class DeleteStore:
    """Tombstones in `deleted_documents` stop automatic syncs from re-adding a contract the owner deleted."""

    def __init__(self, db, clock):
        self.db = db
        self.clock = clock

    def is_deleted(self, original_sha256):
        """True when the owner deleted the document with these original bytes."""
        rows = self.db.query("SELECT 1 FROM deleted_documents WHERE original_sha256=?", (original_sha256,))
        return bool(rows)

    def forget(self, original_sha256):
        """Drop a tombstone (an explicit owner re-upload restores the contract)."""
        self.db.execute("DELETE FROM deleted_documents WHERE original_sha256=?", (original_sha256,))

    def delete_contract(self, document_id, item_id, original_sha256):
        """Delete the document, its evidence, cost, item, owner axes and direction override, and record the tombstone atomically."""
        with self.db.transaction():
            conn = self.db.conn
            for sql in BY_DOCUMENT:
                conn.execute(sql, (document_id,))
            for sql in BY_ITEM:
                conn.execute(sql, (item_id,))
            conn.execute("DELETE FROM documents WHERE id=?", (document_id,))
            conn.execute("INSERT INTO deleted_documents(original_sha256, item_id, deleted_at) VALUES (?,?,?) "
                         "ON CONFLICT(original_sha256) DO UPDATE SET item_id=excluded.item_id, "
                         "deleted_at=excluded.deleted_at", (original_sha256, item_id, self.clock.stamp()))
