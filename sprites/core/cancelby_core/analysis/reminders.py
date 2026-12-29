"""Reminder projection (core -> notifier): only verified established deadlines, Keep deactivates.

The projection carries no recipients, URLs or document text, only item IDs, dates, decisions,
operations and record hashes, exactly as contracts/reminders.schema.json allows.
"""

import hashlib
import json

from .. import contracts

ELIGIBLE_DEADLINES = ("explicit", "calculated")


def record_sha256(result):
    """Stable hash of a derived item result (canonical JSON)."""
    return hashlib.sha256(json.dumps(result, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def reminder_date(result):
    """Eastern reminder date: the New York display date for exact instants, else the written date."""
    fields = result.get("fields", {})
    if fields.get("utc_instant") and fields.get("display_date"):
        return fields["display_date"]
    return result["date"]


def is_eligible(result):
    """Verified evidence AND an established dated deadline; assumptions and pending reviews never qualify."""
    return (result.get("evidence") == "verified" and result.get("deadline") in ELIGIBLE_DEADLINES
            and result.get("date") is not None and not result.get("fields", {}).get("review_required"))


def _entry(item, decision, deadline, operation):
    entry = {"item": item["id"], "deadline": deadline, "decision": decision, "operation": operation,
             "record_sha256": item["record_sha256"]}
    instant = item["result"].get("fields", {}).get("utc_instant")
    if instant and operation == "evaluate":
        entry["cutoff"] = instant
    return entry


def _retired(item_id, deadline):
    """Deactivate entry for a previously projected item that no longer exists (deleted contract)."""
    digest = hashlib.sha256(f"retired|{item_id}|{deadline}".encode("utf-8")).hexdigest()
    return {"item": item_id, "deadline": deadline, "decision": "not_decided", "operation": "deactivate",
            "record_sha256": digest}


def build(items, decisions, logical_day, revision, previously_projected):
    """Projection dict for one logical day. previously_projected: {item_id: last deadline}.

    Previously projected items that no longer exist are deactivated so their calendar events go inactive.
    """
    entries = []
    for item in items:
        decision = decisions.get(item["id"], "not_decided")
        if is_eligible(item["result"]):
            operation = "deactivate" if decision == "keep" else "evaluate"
            entries.append(_entry(item, decision, reminder_date(item["result"]), operation))
        elif item["id"] in previously_projected:
            entries.append(_entry(item, decision, previously_projected[item["id"]], "deactivate"))
    present = {item["id"] for item in items}
    entries.extend(_retired(gone, previously_projected[gone]) for gone in sorted(set(previously_projected) - present))
    projection = {"version": "1.0", "job": f"PROJ-{logical_day.strftime('%Y%m%d')}-R{revision}",
                  "logical_day": logical_day.isoformat(), "state_revision": revision, "items": entries}
    return contracts.validate("reminders", projection)
