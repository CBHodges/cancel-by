"""Whole agent runs: Box sync (watch -> read -> prove -> calculate -> export) and owner uploads."""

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
        try:
            data = agent.box.download(entry["id"])
        except ValueError as exc:
            tl.step("quarantine_read", "rejected", "deterministic", file=entry["name"], reason=str(exc))
            continue
        agent.ingest(data, entry["name"], "box", entry["id"], tl)
    state.recompute(agent, tl)
    export_to_box(agent, tl)
    return tl.run_id


def upload(agent, data, filename, tl=None):
    """Owner browser upload: same pipeline, recorded as an upload occurrence."""
    tl = tl or agent.timeline()
    outcome = agent.ingest(data, filename, "upload", filename, tl)
    state.recompute(agent, tl)
    return outcome, tl.run_id
