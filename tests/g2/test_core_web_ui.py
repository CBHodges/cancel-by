"""T_UI / T_IX_*: decisions, green/gray TOC, highlights, manual values, escaping, uploads and accessibility."""

import re

import pytest

from cancelby_core import contracts
from web_support import bearer, build, login


@pytest.fixture
def owner(tmp_path):
    client, app, creds = build(tmp_path, ids=("F05", "F11", "F04", "F10"))
    return client, app, creds, login(client, creds)


def _item(client, company):
    return next(r for r in client.get("/api/items").json()["items"] if r["company"] == company)


def test_T_UI_decision_persists_after_reload_with_history(owner):
    client, _, _, csrf = owner
    row = _item(client, "Ember Vale Demo Ltd.")
    response = client.post(f"/api/items/{row['item']}/decision", json={"decision": "keep", "expected_version": 0},
                           headers=csrf)
    assert response.json() == {"decision": "keep", "version": 1}
    reloaded = _item(client, "Ember Vale Demo Ltd.")
    assert (reloaded["decision"], reloaded["decision_version"]) == ("keep", 1)
    assert [h["decision"] for h in client.get(f"/api/items/{row['item']}").json()["history"]] == ["keep"]


def test_T_IX_DECISION_SEMANTICS_stale_version_conflicts(owner):
    client, _, _, csrf = owner
    item = _item(client, "Ember Vale Demo Ltd.")["item"]
    client.post(f"/api/items/{item}/decision", json={"decision": "keep", "expected_version": 0}, headers=csrf)
    stale = client.post(f"/api/items/{item}/decision", json={"decision": "plan_to_cancel", "expected_version": 0},
                        headers=csrf)
    assert stale.status_code == 409
    bad = client.post(f"/api/items/{item}/decision", json={"decision": "cancel_now", "expected_version": 1},
                      headers=csrf)
    assert bad.status_code == 422


def test_T_IX_GREEN_GATE_green_only_for_decided_verified_established(owner):
    client, _, _, csrf = owner
    f05, f11 = _item(client, "Ember Vale Demo Ltd."), _item(client, "Kestrel Beam Demo Ltd.")
    for row in (f05, f11):
        client.post(f"/api/items/{row['item']}/decision", json={"decision": "keep", "expected_version": 0},
                    headers=csrf)
    assert _item(client, "Ember Vale Demo Ltd.")["color"] == "green"
    kestrel = _item(client, "Kestrel Beam Demo Ltd.")
    assert (kestrel["color"], kestrel["deadline"], kestrel["evidence"]) == ("gray", "assumption", "partial")
    assert kestrel["uncertainty"] == "Planning fallback — notice period unknown; verify terms."


def test_T_UI_manual_value_never_becomes_evidence(owner):
    client, _, _, csrf = owner
    item = _item(client, "Kestrel Beam Demo Ltd.")["item"]
    before = client.get(f"/api/items/{item}").json()["result"]
    response = client.post(f"/api/items/{item}/user-values", json={"field": "notice_days", "value": "30"},
                           headers=csrf)
    assert response.json()["user_values"][0]["source_label"] == "entered by you"
    after = client.get(f"/api/items/{item}").json()
    assert after["result"] == before and after["result"]["deadline"] == "assumption"
    assert "entered by you" in client.get(f"/items/{item}").text


def test_T_IX_HEADER_A11Y_dashboard_semantics(owner):
    html = owner[0].get("/").text
    for needle in ('lang="en"', '<nav aria-label="Main">', 'class="skip"', "Signed in as owner", "<h1>",
                   'aria-live="polite"', "Last successful morning run"):
        assert needle in html
    assert "Not decided" in html  # text label accompanies color


def test_dashboard_shows_cancel_by_dates_and_flags(owner):
    html = owner[0].get("/").text
    assert "Cancel by 2027-01-16" in html and "gmail: off / not connected" in html


def test_item_page_highlights_quotes_and_shows_offsets(owner):
    client = owner[0]
    item = _item(client, "Dune Orbit Demo Ltd.")["item"]
    html = client.get(f"/items/{item}").text
    assert '<mark title="explicit_cutoff">' in html and "Asia/Tokyo" in html
    detail = client.get(f"/api/items/{item}").json()
    assert detail["result"]["fields"]["display_date"] == "2027-01-07"
    for record in detail["verified_records"]:
        contracts.validate("verified", record)


def test_not_applicable_item_shows_its_label(owner):
    item = _item(owner[0], "Juniper Tide Demo Ltd.")
    assert (item["deadline"], item["date"]) == ("not_applicable", None)
    assert item["uncertainty"].startswith("Does not auto-renew")


def test_T_IX_ESCAPING_document_markup_is_inert(owner):
    client, _, _, csrf = owner
    hostile = ("Company: <script>alert(1)</script> Ltd.\nThe next renewal date is 2027-03-01.\n"
               "<img src=x onerror=alert(2)>\n").encode("utf-8")
    upload = client.post("/api/uploads", content=hostile, headers={**csrf, "X-Filename": "evil.txt"})
    assert upload.json()["outcome"]["status"] == "ingested"
    before = {r["item"] for r in client.get("/api/items").json()["items"]}
    assert len(before) == 5  # four fixtures plus the hostile upload, shown as an unknown company
    for item in before:
        page = client.get(f"/items/{item}").text
        assert "<script>alert(1)</script>" not in page and "<img src=x" not in page
    pages = [client.get(f"/items/{i}").text for i in before]
    assert any("&lt;script&gt;alert(1)&lt;/script&gt;" in page for page in pages)


def test_T_IX_UPLOAD_oversize_refused_with_413(owner):
    client, _, _, csrf = owner
    big = b"a" * (10 * 1024 * 1024 + 1)
    response = client.post("/api/uploads", content=big, headers={**csrf, "X-Filename": "big.txt"})
    assert response.status_code == 413


def test_upload_unsupported_type_reports_rejection(owner):
    client, _, _, csrf = owner
    response = client.post("/api/uploads", content=b"MZ", headers={**csrf, "X-Filename": "x.exe"})
    assert response.json()["outcome"] == {"status": "rejected", "reason": "unsupported"}


def test_box_sync_endpoint_returns_timeline(owner):
    client, _, _, csrf = owner
    run_id = client.post("/api/box/sync", headers=csrf).json()["run_id"]
    events = client.get(f"/api/timeline?run_id={run_id}").json()["events"]
    assert events[0]["step"] == "box_watch" and events[-1]["step"] == "box_audit_log"
    assert all("title" in e["detail"] for e in events)


def test_T_REV3_LAST_SUCCESS_INDICATOR_updates_from_notifier_report(owner):
    client, _, creds, _ = owner
    report = {"run_key": "morning-check:2027-01-09", "logical_date": "2027-01-09", "status": "completed",
              "trigger": "schedule", "finished_at": "2027-01-09T13:00:05Z"}
    assert client.post("/api/notifier/runs", json=report, headers=bearer(creds)).status_code == 200
    status = client.get("/api/items").json()["status"]
    assert status["last_successful_run"]["logical_date"] == "2027-01-09"
    assert re.search(r"2027-01-09\s*\(schedule", client.get("/").text)


def test_failed_notifier_run_does_not_count_as_success(owner):
    client, _, creds, _ = owner
    report = {"run_key": "morning-check:2027-01-10", "logical_date": "2027-01-10", "status": "failed",
              "trigger": "schedule", "finished_at": "2027-01-10T13:00:05Z"}
    client.post("/api/notifier/runs", json=report, headers=bearer(creds))
    assert client.get("/api/items").json()["status"]["last_successful_run"] is None


def test_unknown_item_pages_404(owner):
    client, _, _, csrf = owner
    assert client.get("/items/ITEM-NOPE").status_code == 404
    assert client.post("/api/items/ITEM-NOPE/decision", json={"decision": "keep", "expected_version": 0},
                       headers=csrf).status_code == 404
