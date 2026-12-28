"""Contract cost per item: extract once per artifact (stored; existing rows backfill lazily), gate, attach.

Prices come only from stored document text (and, for synthetic demo fixtures, their hash-pinned pricing
addenda). Prices read by OCR stay withheld until the owner confirms the scanned terms (safeguard 1).
Cost never enters the engine result, so reminder record hashes and deadlines are unaffected.
"""

from ..pricing import addenda, extract, rollup, summary

EXTRACTOR_VERSION = "price-1"


def version():
    """Extractor version plus the addenda fingerprint; a change re-extracts every stored cost record."""
    return f"{EXTRACTOR_VERSION}:{addenda.digest()}"


def candidates_for(original_sha256, artifact, filename):
    """Price candidates from a document's own text plus any synthetic addendum attached to it."""
    text = artifact["text"] if artifact and artifact.get("status") == "ok" and artifact.get("text") else ""
    found = extract.candidates(text, filename, "document") if text else []
    for name, add_text in addenda.for_document(original_sha256, text):
        found += extract.candidates(add_text, name, "addendum")
    return found


def ensure(agent):
    """{document_id: candidates}; extracts and stores any missing or stale record (idempotent backfill)."""
    stored, current, out = agent.costs.all(), version(), {}
    for doc in agent.evidence.documents():
        artifact = agent.evidence.latest_artifact(doc["id"])
        artifact_id = artifact["id"] if artifact else None
        record = stored.get(doc["id"])
        if record is None or record["artifact_id"] != artifact_id or record["version"] != current:
            seen = agent.evidence.occurrences(doc["id"])
            name = seen[0]["filename"] if seen else f"document-{doc['id']}"
            found = candidates_for(doc["original_sha256"], artifact, name)
            agent.costs.put(doc["id"], artifact_id, current, found)
            record = {"candidates": found}
        out[doc["id"]] = record["candidates"]
    return out


def _gated(result):
    fields = result.get("fields", {})
    return fields.get("method") in ("ocr", "mixed") and not fields.get("review_confirmed")


def item_costs(agent):
    """{item_id: (cost view, cost key)}; the key groups documents of one subscription so totals count it once."""
    found = ensure(agent)
    out = {}
    for item in agent.items.items():
        view = summary.summarize(found.get(item["document_id"], []), gated=_gated(item["result"]))
        out[item["id"]] = (view, item.get("subscription_id") or item["id"])
    return out


def item_cost(agent, item_id):
    """Cost view for one item (status not_stated when the item is unknown)."""
    return item_costs(agent).get(item_id, (summary.summarize([]), item_id))[0]


def attach(agent, rows):
    """Add cost, cost_key and cost_counted to Table of Contents rows (in place); returns rows."""
    costs = item_costs(agent)
    for row in rows:
        row["cost"], row["cost_key"] = costs.get(row["item"], (summary.summarize([]), row["item"]))
    return rollup.mark_counted(rows)
