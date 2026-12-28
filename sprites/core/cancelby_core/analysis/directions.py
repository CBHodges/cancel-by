"""Attach each contract's effective money direction (owner override, else auto-detection) to rows and items.

Rows must already carry their cost view (analysis/costs.py). Detection reads the latest stored document text
and the optional owner name aliases from settings; it is display-only and never touches engine results.
"""

from ..pricing import direction

EMPTY = {"status": "not_stated"}


def _text(agent, document_id):
    artifact = agent.evidence.latest_artifact(document_id) if document_id is not None else None
    return artifact["text"] if artifact and artifact.get("status") == "ok" and artifact.get("text") else ""


def _owner_aliases(agent):
    return getattr(agent.settings, "owner_names", ()) or ()


def effective(agent, item, cost, overrides=None):
    """Direction view for one stored item and its cost view (override wins over auto-detection)."""
    overrides = agent.directions.all() if overrides is None else overrides
    chosen = overrides.get(item["id"])
    auto = direction.detect(_text(agent, item["document_id"]), (cost or EMPTY)["status"], _owner_aliases(agent))
    if chosen:
        out = direction.view(chosen, "override")
    else:
        out = direction.view(auto["direction"], "auto", auto["reason"])
    out["direction_auto"] = auto["direction"]
    return out


def attach(agent, rows):
    """Add direction, direction_label, direction_short, direction_source and reasons to rows (in place)."""
    overrides, items = agent.directions.all(), {i["id"]: i for i in agent.items.items()}
    for row in rows:
        item = items.get(row["item"]) or {"id": row["item"], "document_id": None}
        row.update(effective(agent, item, row.get("cost"), overrides))
    return rows


def item_direction(agent, item_id, cost):
    """Direction view for one item id (None when the item is unknown)."""
    item = agent.items.item(item_id)
    return effective(agent, item, cost) if item else None
