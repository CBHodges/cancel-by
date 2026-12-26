"""SQLite storage: WAL mode, consistent snapshots, optimistic decisions with append-only history."""

import hashlib
import sqlite3

import pytest

from cancelby_core.clock import Clock
from cancelby_core.storage.db import Database
from cancelby_core.storage.item_store import ConcurrencyError, ItemStore


@pytest.fixture
def db(tmp_path):
    database = Database(tmp_path / "core.sqlite3")
    yield database
    database.close()


def test_file_database_uses_wal(db):
    assert db.query("PRAGMA journal_mode")[0]["journal_mode"] == "wal"


def test_snapshot_is_consistent_and_hash_matches(db, tmp_path):
    store = ItemStore(db, Clock(as_of="2027-01-01"))
    store.set_decision("ITEM-A", "keep", 0)
    digest = db.snapshot(tmp_path / "snap" / "copy.sqlite3")
    assert hashlib.sha256((tmp_path / "snap" / "copy.sqlite3").read_bytes()).hexdigest() == digest
    copy = sqlite3.connect(tmp_path / "snap" / "copy.sqlite3")
    assert copy.execute("SELECT decision, version FROM decisions").fetchall() == [("keep", 1)]
    copy.close()


def test_decisions_optimistic_concurrency_and_history(db):
    store = ItemStore(db, Clock(as_of="2027-01-01"))
    assert store.decision("ITEM-A") == ("not_decided", 0)
    assert store.set_decision("ITEM-A", "plan_to_cancel", 0) == 1
    with pytest.raises(ConcurrencyError):
        store.set_decision("ITEM-A", "keep", 0)
    assert store.set_decision("ITEM-A", "keep", 1) == 2
    assert [(h["decision"], h["version"]) for h in store.decision_history("ITEM-A")] == [
        ("plan_to_cancel", 1), ("keep", 2)]


def test_unknown_decision_rejected(db):
    with pytest.raises(ValueError):
        ItemStore(db, Clock(as_of="2027-01-01")).set_decision("ITEM-A", "cancel_now", 0)


def test_decisions_survive_reopen(tmp_path):
    first = Database(tmp_path / "core.sqlite3")
    ItemStore(first, Clock(as_of="2027-01-01")).set_decision("ITEM-A", "keep", 0)
    first.close()
    second = Database(tmp_path / "core.sqlite3")
    assert ItemStore(second, Clock(as_of="2027-01-01")).decision("ITEM-A") == ("keep", 1)
    second.close()
