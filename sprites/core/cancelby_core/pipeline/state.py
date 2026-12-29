"""Derived state: recompute item results, Table of Contents, reminder projection, OCR review and Box export."""

from ..analysis import proof, reminders, status
from ..analysis.item_result import evaluate_all
from ..engine.outcome import ENGINE_VERSION
from ..engine.terms import EngineOptions

PROJECTED_KEY = "projected_items"
RETIRING_KEY = "retiring_items"


def _docs(agent):
    docs = []
    for row in agent.evidence.documents():
        artifact = agent.evidence.latest_artifact(row["id"])
        occurrence = agent.evidence.occurrences(row["id"])
        item = f"ITEM-{row['original_sha256'][:12].upper()}"
        ocr = bool(artifact and artifact["method"] in ("ocr", "mixed"))
        review_ok = bool(ocr and agent.items.review_confirmed(item, artifact["artifact_sha256"]))
        docs.append({"doc_id": row["id"], "item": item, "ref": occurrence[0]["filename"] if occurrence else item,
                     "artifact": artifact, "claims": agent.evidence.claims(artifact["id"]) if artifact else [],
                     "ocr": ocr, "review_ok": review_ok})
    return docs


def options(settings):
    """Engine opt-ins come only from explicit configuration (default off)."""
    return EngineOptions(opt_in_trial_fallback=settings.opt_in_fallbacks,
                         opt_in_renewal_fallback=settings.opt_in_fallbacks)


def recompute(agent, tl=None):
    """Re-derive every item; bump the state revision when any record changed. Returns item rows."""
    docs = _docs(agent)
    results = evaluate_all(docs, agent.clock.as_of(), options(agent.settings))
    before = {i["id"]: i["record_sha256"] for i in agent.items.items()}
    changed = False
    for doc in docs:
        result = results[doc["doc_id"]]
        result["fields"]["opt_in_source"] = "configuration" if agent.settings.opt_in_fallbacks else None
        sha = reminders.record_sha256(result)
        changed = changed or before.get(doc["item"]) != sha
        agent.items.put_item(doc["item"], doc["doc_id"], result["fields"].get("subscription_id"),
                             result["fields"].get("company"), result, sha)
    if changed:
        agent.ops.bump_revision()
    items = agent.items.items()
    if tl is not None:
        tl.step("date_math", "ok", "deterministic", as_of=agent.clock.as_of().isoformat(),
                simulated_clock=agent.clock.simulated,
                items=[{"item": i["id"], "company": i["company"], "deadline": i["result"]["deadline"],
                        "date": i["result"]["date"], "rule_ids": i["result"]["rule_ids"]} for i in items])
    return items


def table_of_contents(agent):
    """Green/gray Table of Contents rows for every item, with exact verified proof quotes when proven."""
    rows, docs = [], {d["item"]: d for d in _docs(agent)}
    for item in agent.items.items():
        decision, version = agent.items.decision(item["id"])
        row = status.toc_entry(item, decision, version)
        doc = docs.get(item["id"])
        row["proof_quotes"] = proof.proof_quotes(item["result"], doc["claims"] if doc else [])
        rows.append(row)
    return rows


def projection(agent, logical_day):
    """Fresh reminder projection for the notifier; remembers projected items so stale ones deactivate."""
    items = agent.items.items()
    decisions = {i["id"]: agent.items.decision(i["id"])[0] for i in items}
    previous = agent.ops.get_json(PROJECTED_KEY, {})
    built = reminders.build(items, decisions, logical_day, agent.ops.revision(), previous)
    for entry in built["items"]:
        if entry["operation"] == "evaluate":
            previous[entry["item"]] = entry["deadline"]
    _forget_retired(agent, previous, {i["id"] for i in items}, logical_day.isoformat())
    agent.ops.put_json(PROJECTED_KEY, previous)
    return built


def _forget_retired(agent, previous, present, day):
    """Deleted items are deactivated for the whole logical day they vanished on, then forgotten."""
    retiring = {k: v for k, v in agent.ops.get_json(RETIRING_KEY, {}).items() if k not in present}
    for gone in set(previous) - present:
        first = retiring.setdefault(gone, day)
        if first < day:
            del previous[gone], retiring[gone]
    agent.ops.put_json(RETIRING_KEY, retiring)


def confirm_review(agent, item_id, artifact_sha256, confirm=True):
    """Owner confirms (or revokes) OCR terms for the exact artifact hash shown on screen."""
    doc = next((d for d in _docs(agent) if d["item"] == item_id), None)
    if doc is None or not doc["ocr"]:
        raise KeyError("no scanned item with that id")
    if doc["artifact"]["artifact_sha256"] != artifact_sha256:
        raise ValueError("artifact changed since it was shown; review again")
    agent.items.record_review(item_id, artifact_sha256, "confirm" if confirm else "revoke")
    return recompute(agent)


def deadline_export(agent):
    """core_to_box_deadline_export record (verified snapshot of every item's status and proof quotes)."""
    rows, docs = [], {d["item"]: d for d in _docs(agent)}
    for item in agent.items.items():
        result, fields = item["result"], item["result"].get("fields", {})
        doc = docs[item["id"]]
        rows.append({"item_id": item["id"], "name": item["company"], "decision": agent.items.decision(item["id"])[0],
                     "evidence_status": result["evidence"], "deadline_status": result["deadline"],
                     "cancel_by_date": result["date"], "cancel_by_instant_utc": fields.get("utc_instant"),
                     "source_zone": fields.get("time_zone"),
                     "assumption_label": result.get("label") if result["deadline"] == "assumption" else None,
                     "proof_quotes": [c["quote"] for c in doc["claims"] if c["status"] == "verified"]})
    return {"generated_at": agent.clock.stamp(), "as_of": agent.clock.as_of().isoformat(),
            "engine_version": ENGINE_VERSION, "items": rows}
