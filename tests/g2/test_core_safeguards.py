"""The four locked safeguards, end to end across core and notifier."""

from datetime import date

import walking_skeleton
import ws_stack
from cancelby_core.pipeline import runs
from cancelby_core.settings import MAX_DOCUMENT_BYTES


def _stack(tmp_path, fixture="F05", as_of="2027-01-09"):
    core = ws_stack.build_core(tmp_path, [fixture], as_of)
    runs.box_sync(core["agent"])
    return core, ws_stack.build_notifier(tmp_path, core)


def _close(core):
    core["client"].close()
    core["agent"].db.close()


def test_safeguard_2_limit_is_ten_mebibytes():
    assert MAX_DOCUMENT_BYTES == 10 * 1024 * 1024


def test_safeguard_3_keep_suppresses_reminders(tmp_path):
    core, notifier = _stack(tmp_path)
    client = core["client"]
    item = client.get("/api/items").json()["items"][0]["item"]
    assert client.post(f"/api/items/{item}/decision", json={"decision": "keep", "expected_version": 0},
                       headers={"X-CSRF-Token": core["csrf"]}).status_code == 200
    projection = notifier["core"].fetch_projection(date(2027, 1, 9))
    assert [e["operation"] for e in projection["items"]] == ["deactivate"]
    record = walking_skeleton._notify(notifier, "2027-01-09")
    assert record["status"] == "completed"
    assert notifier["gmail"].messages() == [] and notifier["calendar"].events() == []
    _close(core)


def test_safeguard_3_keep_after_delivery_deactivates_without_new_mail(tmp_path):
    core, notifier = _stack(tmp_path, as_of="2027-01-09")
    walking_skeleton._notify(notifier, "2027-01-09")
    client = core["client"]
    item = client.get("/api/items").json()["items"][0]["item"]
    client.post(f"/api/items/{item}/decision", json={"decision": "keep", "expected_version": 0},
                headers={"X-CSRF-Token": core["csrf"]})
    projection = notifier["core"].fetch_projection(date(2027, 1, 10))
    assert [e["operation"] for e in projection["items"]] == ["deactivate"]
    assert len(notifier["gmail"].messages()) == 1
    _close(core)


def test_safeguard_4_duplicate_delivery_prevented(tmp_path):
    core, notifier = _stack(tmp_path)
    statuses = [walking_skeleton._notify(notifier, "2027-01-09")["status"] for _ in range(3)]
    assert statuses == ["completed", "duplicate", "duplicate"]
    assert len(notifier["gmail"].messages()) == 1 and len(notifier["calendar"].events()) == 1
    _close(core)


def test_safeguard_2_upload_over_limit_refused(tmp_path):
    core, _ = _stack(tmp_path)
    response = core["client"].post("/api/uploads", content=b"x" * (MAX_DOCUMENT_BYTES + 1),
                                   headers={"X-CSRF-Token": core["csrf"], "X-Filename": "big.txt"})
    assert response.status_code == 413
    _close(core)


def test_safeguard_2_upload_at_limit_is_accepted_for_reading(tmp_path):
    core, _ = _stack(tmp_path)
    response = core["client"].post("/api/uploads", content=b"a" * MAX_DOCUMENT_BYTES,
                                   headers={"X-CSRF-Token": core["csrf"], "X-Filename": "edge.txt"})
    assert response.status_code == 200
    _close(core)
