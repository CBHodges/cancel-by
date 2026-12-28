"""Owner money direction overrides: SQLite persistence across recompute, re-sync and reopen; delete clean-up."""

import sqlite3

import pytest

from cancelby_core.pipeline import deletion, runs, state
from cancelby_core.storage.db import Database
from cancelby_core.web import views
from core_support import make_agent
from direction_support import CONSULTING, NDA, OWNER, ingest


def _directions(agent):
    return {r["item"]: (r["direction"], r["direction_source"]) for r in views.toc(agent)}


@pytest.fixture
def agent(tmp_path):
    db = Database(tmp_path / "core.sqlite3")
    agent = make_agent(tmp_path, ["F05", "F11"], db=db)
    agent.settings.owner_names = OWNER
    runs.box_sync(agent)
    yield agent
    db.close()


def test_rows_items_and_json_carry_effective_direction_label_and_source(agent):
    consulting, nda = ingest(agent, CONSULTING, "c.txt"), ingest(agent, NDA, "n.txt")
    rows = {r["item"]: r for r in views.toc(agent)}
    assert rows[consulting]["direction"] == "earning" and rows[consulting]["direction_label"] == "Money In"
    assert rows[nda]["direction"] == "neutral" and rows[nda]["direction_label"] == "No Cost / Neutral"
    assert all(r["direction_source"] == "auto" and r["direction_reason"] for r in rows.values())
    detail = views.item_detail(agent, consulting)
    assert (detail["direction"], detail["direction_source"], detail["direction_auto"]) == ("earning", "auto", "earning")


def test_override_wins_and_survives_recompute_and_resync(agent):
    ember = next(i["id"] for i in agent.items.items() if i["company"] == "Ember Vale Demo Ltd.")
    assert _directions(agent)[ember] == ("paying", "auto")
    agent.directions.put(ember, "earning")
    state.recompute(agent)
    runs.box_sync(agent)
    assert _directions(agent)[ember] == ("earning", "override")
    assert views.item_detail(agent, ember)["direction_reason"] == "Set by you"
    agent.directions.clear(ember)
    assert _directions(agent)[ember] == ("paying", "auto")


def test_override_survives_reopening_the_database(tmp_path, agent):
    ember = next(i["id"] for i in agent.items.items() if i["company"] == "Ember Vale Demo Ltd.")
    agent.directions.put(ember, "neutral")
    agent.db.close()
    reopened = make_agent(tmp_path, ["F05", "F11"], db=Database(tmp_path / "core.sqlite3"))
    try:
        assert reopened.directions.get(ember) == "neutral"
        assert _directions(reopened)[ember] == ("neutral", "override")
    finally:
        reopened.db.close()


def test_unknown_values_are_rejected_by_the_store(agent):
    with pytest.raises(ValueError):
        agent.directions.put("ITEM-X", "sideways")
    assert agent.directions.all() == {}


def test_existing_database_without_the_table_upgrades_on_start(tmp_path):
    path = tmp_path / "old.sqlite3"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    conn.close()
    db = Database(path)
    try:
        tables = {r["name"] for r in db.query("SELECT name FROM sqlite_master WHERE type='table'")}
        assert "direction_overrides" in tables and "items" in tables
    finally:
        db.close()


def test_deleting_a_contract_removes_its_override(agent):
    consulting = ingest(agent, CONSULTING, "c.txt")
    agent.directions.put(consulting, "paying")
    deletion.delete_item(agent, consulting)
    assert agent.directions.all() == {}
    assert not agent.db.query("SELECT 1 FROM direction_overrides WHERE item_id=?", (consulting,))
    again = ingest(agent, CONSULTING, "c.txt")
    assert again == consulting and _directions(agent)[again] == ("earning", "auto")
