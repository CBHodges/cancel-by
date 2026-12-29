"""Owner contract Delete: API auth (401/403/404), clean removal of dependents, tombstones vs sync and re-upload."""

import pytest

from cancelby_core.inbox.email_ingest import ingest_file
from cancelby_core.pipeline import deletion, runs, state
from cancelby_core.storage.db import Database
from core_support import by_source, make_agent
from g2_support import fixture_bytes
from web_support import build, login

DOCUMENT_TABLES = ("occurrences", "artifacts", "costs", "items")
ITEM_TABLES = ("reviews", "decisions", "decision_history", "user_values")


@pytest.fixture
def owner(tmp_path):
    client, app, creds = build(tmp_path, ids=("F05", "F10", "F11", "F13"))
    return client, app, login(client, creds)


def _ember(client):
    return next(r for r in client.get("/api/items").json()["items"] if r["company"] == "Ember Vale Demo Ltd.")


def _count(db, table, column, value):
    return db.query(f"SELECT COUNT(*) AS n FROM {table} WHERE {column}=?", (value,))[0]["n"]  # fixed test table names


def _claims(db, doc_id):
    return db.query("SELECT COUNT(*) AS n FROM claims WHERE artifact_id IN "
                    "(SELECT id FROM artifacts WHERE document_id=?)", (doc_id,))[0]["n"]


def test_owner_delete_removes_item_and_every_dependent_row(owner):
    client, app, csrf = owner
    agent, item = app.state.agent, _ember(client)["item"]
    doc_id = agent.items.item(item)["document_id"]
    assert client.post(f"/api/items/{item}/decision", json={"decision": "keep", "expected_version": 0},
                       headers=csrf).status_code == 200
    assert client.post(f"/api/items/{item}/user-values", json={"field": "note", "value": "synthetic"},
                       headers=csrf).status_code == 200
    agent.items.record_review(item, "0" * 64, "confirm")
    assert _claims(agent.db, doc_id) > 0 and _count(agent.db, "costs", "document_id", doc_id) == 1
    revision = agent.ops.revision()
    response = client.delete(f"/api/items/{item}", headers=csrf)
    assert response.status_code == 200
    assert response.json() == {"ok": True, "deleted": item, "company": "Ember Vale Demo Ltd.",
                               "state_revision": revision + 1}
    assert item not in {r["item"] for r in client.get("/api/items").json()["items"]}
    assert client.get(f"/api/items/{item}").status_code == 404 and client.get(f"/items/{item}").status_code == 404
    assert _count(agent.db, "documents", "id", doc_id) == 0 and _claims(agent.db, doc_id) == 0
    assert all(_count(agent.db, t, "document_id", doc_id) == 0 for t in DOCUMENT_TABLES)
    assert all(_count(agent.db, t, "item_id", item) == 0 for t in ITEM_TABLES)
    assert _count(agent.db, "deleted_documents", "item_id", item) == 1
    assert len(client.get("/api/items").json()["items"]) == 3  # the other contracts are untouched


def test_delete_requires_login(owner):
    client, _, csrf = owner
    item = _ember(client)["item"]
    client.post("/api/logout", headers=csrf)
    assert client.delete(f"/api/items/{item}", headers=csrf).status_code == 401


@pytest.mark.parametrize("headers", [{}, {"X-CSRF-Token": "not-the-token"}, {"X-CSRF-Token": ""}])
def test_delete_without_valid_csrf_is_forbidden(owner, headers):
    client, _, _ = owner
    item = _ember(client)["item"]
    assert client.delete(f"/api/items/{item}", headers=headers).status_code == 403
    assert client.get(f"/api/items/{item}").status_code == 200


def test_delete_unknown_item_is_404(owner):
    client, _, csrf = owner
    assert client.delete("/api/items/ITEM-000000000000", headers=csrf).status_code == 404
    assert len(client.get("/api/items").json()["items"]) == 4


def test_deleted_contract_stays_deleted_after_recompute_and_box_sync(tmp_path):
    agent = make_agent(tmp_path, ["F05", "F11"])
    runs.box_sync(agent)
    item = by_source(agent, "F05")["id"]
    deletion.delete_item(agent, item)
    assert item not in {i["id"] for i in state.recompute(agent)}
    run_id = runs.box_sync(agent)  # the same bytes are still in the watched Box folder
    assert item not in {i["id"] for i in agent.items.items()} and len(agent.items.items()) == 1
    skipped = [e for e in agent.ops.events(run_id) if e["status"] == "skipped"]
    assert [e["detail"]["reason"] for e in skipped] == ["deleted_by_owner"]
    assert item not in {r["item_id"] for r in state.deadline_export(agent)["items"]}


def test_inbox_sync_does_not_resurrect_a_deleted_contract(tmp_path):
    agent = make_agent(tmp_path, ["F05"])
    runs.box_sync(agent)
    item = by_source(agent, "F05")["id"]
    deletion.delete_item(agent, item)
    outcome = ingest_file(agent, fixture_bytes("F05"), "renewal.txt", "agentmail", "inbox/msg-1", agent.timeline())
    state.recompute(agent)
    assert outcome == {"status": "deleted"} and agent.items.items() == []
    assert agent.db.query("SELECT COUNT(*) AS n FROM documents")[0]["n"] == 0


def test_explicit_owner_upload_restores_a_deleted_contract_fresh(tmp_path):
    agent = make_agent(tmp_path, ["F05"])
    runs.box_sync(agent)
    item = by_source(agent, "F05")["id"]
    agent.items.set_decision(item, "keep", 0)
    deletion.delete_item(agent, item)
    outcome, _ = runs.upload(agent, fixture_bytes("F05"), "F05 again.txt")
    assert outcome["status"] == "ingested" and agent.items.item(item) is not None
    assert agent.items.decision(item) == ("not_decided", 0) and agent.items.decision_history(item) == []
    assert agent.db.query("SELECT COUNT(*) AS n FROM deleted_documents")[0]["n"] == 0
    runs.box_sync(agent)  # once restored, sync treats it as an ordinary duplicate
    assert [i["id"] for i in agent.items.items()] == [item]


def test_deleted_item_drops_out_of_the_reminder_projection(tmp_path):
    agent = make_agent(tmp_path, ["F05"], as_of="2027-01-09")
    runs.box_sync(agent)
    item = by_source(agent, "F05")["id"]
    day = agent.clock.as_of()
    assert [e["item"] for e in state.projection(agent, day)["items"]] == [item]
    revision = agent.ops.revision()
    deletion.delete_item(agent, item)
    built = state.projection(agent, day)
    assert built["state_revision"] == revision + 1
    assert all(e["operation"] == "deactivate" for e in built["items"])  # never evaluated for reminders again


def test_existing_database_gains_the_tombstone_table(tmp_path):
    path = tmp_path / "core.sqlite"
    db = Database(path)
    db.execute("DROP TABLE deleted_documents")  # a database created before Delete existed
    db.close()
    reopened = Database(path)
    assert reopened.query("SELECT COUNT(*) AS n FROM deleted_documents")[0]["n"] == 0
    reopened.close()


def test_deleted_item_emits_deactivate_then_is_forgotten(tmp_path):
    from datetime import timedelta
    agent = make_agent(tmp_path, ["F05"], as_of="2027-01-09")
    runs.box_sync(agent)
    item = by_source(agent, "F05")["id"]
    day = agent.clock.as_of()
    deadline = state.projection(agent, day)["items"][0]["deadline"]
    deletion.delete_item(agent, item)
    for _ in range(2):  # every fetch on the day it vanished carries the deactivation
        entries = state.projection(agent, day)["items"]
        assert [(e["item"], e["operation"], e["deadline"]) for e in entries] == [(item, "deactivate", deadline)]
    assert [e["item"] for e in state.projection(agent, day + timedelta(days=1))["items"]] == [item]
    assert state.projection(agent, day + timedelta(days=2))["items"] == []
    assert agent.ops.get_json(state.PROJECTED_KEY) == {} and agent.ops.get_json(state.RETIRING_KEY) == {}
