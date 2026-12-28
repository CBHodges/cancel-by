"""SQLite connection, WAL setup, schema creation and online-backup snapshots."""

import hashlib
import sqlite3
import threading
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
  id INTEGER PRIMARY KEY, original_sha256 TEXT NOT NULL UNIQUE, media TEXT NOT NULL,
  byte_length INTEGER NOT NULL, first_seen TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS occurrences (
  id INTEGER PRIMARY KEY, document_id INTEGER NOT NULL REFERENCES documents(id), source TEXT NOT NULL,
  source_ref TEXT NOT NULL, filename TEXT NOT NULL, received_at TEXT NOT NULL,
  UNIQUE(document_id, source, source_ref));
CREATE TABLE IF NOT EXISTS artifacts (
  id INTEGER PRIMARY KEY, document_id INTEGER NOT NULL REFERENCES documents(id), job TEXT NOT NULL UNIQUE,
  status TEXT NOT NULL, reason TEXT, artifact_sha256 TEXT, method TEXT, engine TEXT, text TEXT,
  spans_json TEXT, diagnostics_json TEXT NOT NULL, reset_ok INTEGER NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS claims (
  id INTEGER PRIMARY KEY, artifact_id INTEGER NOT NULL REFERENCES artifacts(id), position INTEGER NOT NULL,
  field TEXT NOT NULL, value_json TEXT NOT NULL, quote TEXT, status TEXT NOT NULL, error TEXT,
  start INTEGER, end_ INTEGER, utf16_start INTEGER, utf16_end INTEGER, locator_json TEXT,
  extractor TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS items (
  id TEXT PRIMARY KEY, document_id INTEGER NOT NULL UNIQUE REFERENCES documents(id), subscription_id TEXT,
  company TEXT, result_json TEXT NOT NULL, record_sha256 TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reviews (
  id INTEGER PRIMARY KEY, item_id TEXT NOT NULL, artifact_sha256 TEXT NOT NULL, action TEXT NOT NULL,
  at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS decisions (
  item_id TEXT PRIMARY KEY, decision TEXT NOT NULL, version INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS decision_history (
  id INTEGER PRIMARY KEY, item_id TEXT NOT NULL, decision TEXT NOT NULL, version INTEGER NOT NULL,
  actor TEXT NOT NULL, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS user_values (
  id INTEGER PRIMARY KEY, item_id TEXT NOT NULL, field TEXT NOT NULL, value TEXT NOT NULL,
  source_label TEXT NOT NULL, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS timeline (
  id INTEGER PRIMARY KEY, run_id TEXT NOT NULL, seq INTEGER NOT NULL, step TEXT NOT NULL,
  status TEXT NOT NULL, mode TEXT NOT NULL, detail_json TEXT NOT NULL, at TEXT NOT NULL,
  UNIQUE(run_id, seq));
CREATE TABLE IF NOT EXISTS notifier_runs (
  run_key TEXT PRIMARY KEY, logical_date TEXT NOT NULL, status TEXT NOT NULL, trigger TEXT NOT NULL,
  finished_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS costs (
  document_id INTEGER PRIMARY KEY REFERENCES documents(id), artifact_id INTEGER, version TEXT NOT NULL,
  candidates_json TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions (
  token_sha256 TEXT PRIMARY KEY, csrf TEXT NOT NULL, created_at TEXT NOT NULL, expires_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS deleted_documents (
  original_sha256 TEXT PRIMARY KEY, item_id TEXT NOT NULL, deleted_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS direction_overrides (
  item_id TEXT PRIMARY KEY, direction TEXT NOT NULL, updated_at TEXT NOT NULL);
"""


class Database:
    """One SQLite file (or ':memory:') shared by core services; writes are serialised by a lock."""

    def __init__(self, path):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys=ON")
        if self.path != ":memory:":
            self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.executescript(SCHEMA)

    def execute(self, sql, params=()):
        """Run one statement under the write lock and return the cursor."""
        with self.lock:
            return self.conn.execute(sql, params)

    def query(self, sql, params=()):
        """Return all rows for a query as dicts."""
        with self.lock:
            return [dict(row) for row in self.conn.execute(sql, params).fetchall()]

    def transaction(self):
        """Context manager for an explicit IMMEDIATE transaction."""
        return _Transaction(self)

    def snapshot(self, target):
        """Consistent copy via the SQLite online backup API (never a raw WAL file copy); returns sha256."""
        target = Path(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        dest = sqlite3.connect(str(target))
        with self.lock:
            self.conn.backup(dest)
        dest.close()
        return hashlib.sha256(target.read_bytes()).hexdigest()

    def close(self):
        """Close the connection."""
        self.conn.close()


class _Transaction:
    def __init__(self, db):
        self.db = db

    def __enter__(self):
        self.db.lock.acquire()
        self.db.conn.execute("BEGIN IMMEDIATE")
        return self.db

    def __exit__(self, exc_type, exc, tb):
        try:
            self.db.conn.execute("ROLLBACK" if exc_type else "COMMIT")
        finally:
            self.db.lock.release()
        return False
