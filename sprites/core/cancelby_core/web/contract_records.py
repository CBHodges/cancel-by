"""Contract records for "Ask Your Contracts" and the spoken briefing: owner items, demo runs or fixture oracles."""

import json
import re
from pathlib import Path

from ..pipeline import state

QUOTE_LINE = re.compile(r"(?i)renew|notice|cancel|trial|terminat|expir|deadline|billing")
FIXTURE_AS_OF = "2027-01-01"


def _record(row, fields, document, quotes):
    return {"item_id": row.get("item"), "vendor": row.get("company"), "document": document or "",
            "quotes": quotes, "status": f"{row.get('uncertainty') or ''}; {row.get('decision_label') or ''}".strip("; "),
            "renewal_date": fields.get("renewal_date") or "", "cancel_by": row.get("date") or ""}


def agent_records(agent, rows=None):
    """One record per item: Table of Contents row joined with extracted fields and proof quotes."""
    rows = rows if rows is not None else state.table_of_contents(agent)
    fields = {item["id"]: item["result"].get("fields", {}) for item in agent.items.items()}
    return [_record(row, fields.get(row["item"], {}), row.get("source_fixture"),
                    [q["quote"] for q in row.get("proof_quotes") or []]) for row in rows]


def _fixture_quotes(path):
    if path.suffix.lower() != ".txt" or not path.is_file():
        return []
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    return [line.strip() for line in lines if QUOTE_LINE.search(line)][:6]


def fixture_rows(fixtures_dir):
    """Briefing-shaped rows (and quotes) built from the frozen fixture oracles; [] when unavailable."""
    path = Path(fixtures_dir) / "expected" / "oracles.json"
    try:
        oracles = json.loads(path.read_text(encoding="utf-8"))["fixtures"]
    except (OSError, ValueError, KeyError):
        return []
    rows = []
    for key, entry in sorted(oracles.items()):
        oracle = entry.get("oracle", {})
        fields = oracle.get("fields") or {}
        rows.append({"item": f"DEMO-{key}", "company": fields.get("company"), "date": oracle.get("date"),
                     "days_remaining": fields.get("days_remaining"), "decision": "not_decided",
                     "decision_label": "Not decided", "uncertainty": oracle.get("evidence") or "",
                     "source_fixture": Path(entry.get("file", "")).name, "renewal_date": fields.get("renewal_date"),
                     "quotes": _fixture_quotes(Path(fixtures_dir) / entry.get("file", ""))})
    return rows


def fixture_records(fixtures_dir):
    """Ask-able records for the fixture corpus (used before any judge demo run has finished)."""
    return [_record(row, row, row["source_fixture"], row["quotes"]) for row in fixture_rows(fixtures_dir)]


def demo_corpus(app_state):
    """(records, rows, as_of) from the latest finished demo run, else from the fixture oracles."""
    latest = app_state.demo.latest_done() if hasattr(app_state.demo, "latest_done") else None
    if latest is not None:
        agent, as_of = latest
        rows = state.table_of_contents(agent)
        return agent_records(agent, rows), rows, as_of
    rows = fixture_rows(app_state.settings.fixtures_dir)
    return fixture_records(app_state.settings.fixtures_dir), rows, FIXTURE_AS_OF


def index_owner_items(app_state):
    """Best-effort Pinecone indexing of every owner item; never raises (ingestion must not fail)."""
    pinecone = getattr(app_state, "pinecone", None)
    if pinecone is None or not getattr(app_state.settings, "feature_pinecone", False):
        return 0
    try:
        return pinecone.index_records(agent_records(app_state.agent))
    except Exception:  # noqa: BLE001 - indexing is optional and must never break uploads or syncs
        return 0


def remove_owner_item(app_state, item_id):
    """Best-effort Pinecone removal of a deleted owner contract; never raises (local deletion already done)."""
    pinecone = getattr(app_state, "pinecone", None)
    if pinecone is None or not getattr(app_state.settings, "feature_pinecone", False):
        return 0
    try:
        return pinecone.delete_contract(item_id)
    except Exception:  # noqa: BLE001 - a Pinecone outage must never undo or fail the owner's delete
        return 0
