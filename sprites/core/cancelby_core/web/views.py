"""View models for HTML pages and the JSON API: item detail with quote highlights, status strip, calendar links."""

from ..analysis import costs, directions
from ..analysis.status import DECISION_LABELS, is_green, uncertainty_label
from ..analysis.verified_records import build as verified_records
from ..calendar_feed import entries
from ..calendar_feed.google_link import google_calendar_url
from ..pipeline import state


def highlight_segments(text, claims):
    """Split artifact text into plain and highlighted segments for verified quotes (escaped by templates)."""
    ranges = sorted({(c["start"], c["end"], c["field"]) for c in claims
                     if c["status"] == "verified" and c.get("start") is not None})
    segments, cursor = [], 0
    for start, end, field in ranges:
        if start < cursor:
            continue
        if start > cursor:
            segments.append({"text": text[cursor:start], "highlight": False, "field": None})
        segments.append({"text": text[start:end], "highlight": True, "field": field})
        cursor = end
    if cursor < len(text):
        segments.append({"text": text[cursor:], "highlight": False, "field": None})
    return segments


def _document_for(agent, item):
    artifact = agent.evidence.latest_artifact(item["document_id"])
    claims = agent.evidence.claims(artifact["id"]) if artifact else []
    return artifact, claims


def item_detail(agent, item_id):
    """Everything the item page shows, or None when the item does not exist."""
    item = agent.items.item(item_id)
    if item is None:
        return None
    artifact, claims = _document_for(agent, item)
    decision, version = agent.items.decision(item_id)
    result = item["result"]
    review = "image_confirmed" if result["fields"].get("method") in ("ocr", "mixed") else "native_verified"
    text = artifact["text"] if artifact and artifact["text"] else ""
    cost = costs.item_cost(agent, item_id)
    return {**directions.effective(agent, item, cost),
        "item": item_id, "company": item["company"], "result": result, "decision": decision,
        "decision_version": version, "decision_label": DECISION_LABELS[decision],
        "color": "green" if is_green(result, decision) else "gray", "uncertainty": uncertainty_label(result),
        "artifact_sha256": artifact["artifact_sha256"] if artifact else None,
        "method": artifact["method"] if artifact else None, "engine": artifact["engine"] if artifact else None,
        "claims": [{k: c.get(k) for k in ("field", "value", "quote", "status", "error", "start", "end",
                                           "utf16_start", "utf16_end", "locator")} for c in claims],
        "segments": highlight_segments(text, claims),
        "verified_records": verified_records(item_id, artifact, claims, result, review) if artifact else [],
        "history": agent.items.decision_history(item_id), "user_values": agent.items.user_values(item_id),
        "occurrences": len(agent.evidence.occurrences(item["document_id"])),
        "calendar": calendar_links(agent, item_id), "cost": cost,
    }


def status_strip(agent, settings):
    """Dashboard header data: last successful morning run, flags and connection modes."""
    last = agent.ops.last_successful_run()
    return {"last_successful_run": last, "flags": settings.flags, "mode": settings.mode,
            "box_mode": getattr(agent.box, "mode", "unknown"), "reader_mode": getattr(agent.reader, "mode", "?"),
            "extractor_mode": getattr(agent.extractor, "mode", "?"), "state_revision": agent.ops.revision(),
            "as_of": agent.clock.as_of().isoformat(), "simulated_clock": agent.clock.simulated}


def calendar_links(agent, item_id):
    """Add-to-Google-Calendar and .ics download links for a verified, non-Keep deadline, else None."""
    entry = entries.item_entry(agent, item_id)
    if entry is None:
        return None
    return {"google_url": google_calendar_url(entry), "ics_url": f"/items/{item_id}/calendar.ics"}


def toc(agent):
    """Table of Contents rows (green vs gray) with calendar links, contract cost and money direction."""
    rows = directions.attach(agent, costs.attach(agent, state.table_of_contents(agent)))
    for row in rows:
        row["calendar"] = calendar_links(agent, row["item"])
    return rows
