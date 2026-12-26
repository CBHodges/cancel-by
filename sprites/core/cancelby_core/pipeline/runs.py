"""Whole agent runs: Box sync (watch -> read -> prove -> calculate -> export) and owner uploads (.eml too)."""

from ..inbox.email_ingest import ingest_file
from . import state

EXPORT_FOLDER = "cancel-by-exports"


def _box_mode(agent):
    return "live" if getattr(agent.box, "mode", "") == "live" else "simulated"


def export_to_box(agent, tl):
    """Write the verified deadline export to Box and record the audit step."""
    record = state.deadline_export(agent)
    name = f"deadlines-{record['as_of']}-r{agent.ops.revision()}.json"
    try:
        receipt = agent.box.upload_json(EXPORT_FOLDER, name, record)
    except Exception as exc:  # noqa: BLE001 - an audit upload failure is reported, never hidden
        tl.step("box_audit_log", "failed", _box_mode(agent), name=name, error=type(exc).__name__)
        return None
    tl.step("box_audit_log", "ok", _box_mode(agent), name=name, items=len(record["items"]),
            simulated=receipt.get("simulated", False))
    return record


def sync_one(agent, entry, tl):
    """Download and ingest one Box file; any per-file failure is recorded and never aborts the run."""
    name = entry.get("name", "")
    try:
        data = agent.box.download(entry["id"])
    except ValueError as exc:
        tl.step("quarantine_read", "rejected", "deterministic", file=name, reason=str(exc))
        return None
    except Exception as exc:  # noqa: BLE001 - connector/HTTP/timeout errors are isolated per document
        tl.step("quarantine_read", "failed", _box_mode(agent), file=name, stage="box_download",
                error=type(exc).__name__)
        return None
    try:
        return ingest_file(agent, data, name, "box", entry["id"], tl)
    except Exception as exc:  # noqa: BLE001 - one bad document must not skip recalculation or export
        tl.step("quarantine_read", "failed", "deterministic", file=name, stage="ingest", error=type(exc).__name__)
        return None


def box_sync(agent, tl=None):
    """One autonomous pass over the watched Box folder; returns the run id."""
    tl = tl or agent.timeline()
    try:
        files = agent.box.list_files()
    except Exception as exc:  # noqa: BLE001 - connector problems are reported as not connected
        tl.step("box_watch", "not_connected", _box_mode(agent), error=type(exc).__name__)
        return tl.run_id
    tl.step("box_watch", "ok", _box_mode(agent), files=[f["name"] for f in files])
    for entry in files:
        sync_one(agent, entry, tl)
    state.recompute(agent, tl)
    export_to_box(agent, tl)
    return tl.run_id


def upload(agent, data, filename, tl=None):
    """Owner browser upload: same pipeline (.eml split into body + attachments), recorded as an upload."""
    tl = tl or agent.timeline()
    outcome = ingest_file(agent, data, filename, "upload", filename, tl)
    state.recompute(agent, tl)
    return outcome, tl.run_id
