"""Owner contract deletion: remove an item and its document for good, and decide which sources may bring it back.

Tombstone policy: automatic sources (Box sync, AgentMail inbox sync) never re-add a deleted contract, even when
the same bytes are still in the watched folder or inbox. An explicit owner browser upload of the same file is a
deliberate act, so it clears the tombstone and the contract is read again from scratch (earlier decisions,
reviews and manual values stay deleted).
"""

RESTORING_SOURCES = ("upload",)


class UnknownItem(KeyError):
    """No item with that id."""


def blocked(agent, original_sha256, source):
    """True when ingestion must skip these bytes; an owner upload clears the tombstone instead."""
    if not agent.deletions.is_deleted(original_sha256):
        return False
    if source in RESTORING_SOURCES:
        agent.deletions.forget(original_sha256)
        return False
    return True


def delete_item(agent, item_id):
    """Delete one owner contract; bumps the state revision so projections and exports drop it."""
    item = agent.items.item(item_id)
    if item is None:
        raise UnknownItem(item_id)
    rows = agent.db.query("SELECT original_sha256 FROM documents WHERE id=?", (item["document_id"],))
    if not rows:
        raise UnknownItem(item_id)
    agent.deletions.delete_contract(item["document_id"], item_id, rows[0]["original_sha256"])
    revision = agent.ops.bump_revision()
    return {"deleted": item_id, "company": item["company"], "state_revision": revision}
