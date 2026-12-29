"""Notifier SQLite store: permanent run history, run lock, separate Gmail/Calendar delivery records."""

import json
import sqlite3
from contextlib import closing
from datetime import date, datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS run_history (
  run_key TEXT PRIMARY KEY, logical_date TEXT NOT NULL, trigger TEXT NOT NULL,
  started_at TEXT, finished_at TEXT, status TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
  summary TEXT);
CREATE TABLE IF NOT EXISTS gmail_deliveries (
  delivery_key TEXT PRIMARY KEY, run_key TEXT NOT NULL, eastern_date TEXT NOT NULL, item TEXT NOT NULL,
  recipient TEXT, status TEXT NOT NULL, message_id TEXT, error TEXT, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS calendar_deliveries (
  eastern_date TEXT NOT NULL, item TEXT NOT NULL, run_key TEXT NOT NULL, event_key TEXT NOT NULL,
  action TEXT NOT NULL, status TEXT NOT NULL, error TEXT, updated_at TEXT NOT NULL,
  PRIMARY KEY (eastern_date, item));
CREATE TABLE IF NOT EXISTS calendar_events (
  item TEXT PRIMARY KEY, event_key TEXT NOT NULL UNIQUE, event_id TEXT NOT NULL,
  event_date TEXT NOT NULL, active INTEGER NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS projection_seen (
  job TEXT PRIMARY KEY, state_revision INTEGER NOT NULL, logical_day TEXT NOT NULL, seen_at TEXT NOT NULL,
  run_key TEXT);
CREATE TABLE IF NOT EXISTS pending_box_logs (
  name TEXT PRIMARY KEY, record TEXT NOT NULL, created_at TEXT NOT NULL);
"""

LEASE_SECONDS = 30 * 60


class NotifierStore:
    """Thin transactional wrapper; every write commits before returning."""

    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as conn, conn:
            conn.executescript(SCHEMA)
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(projection_seen)")}
            if "run_key" not in columns:  # databases created before run-owned projections
                conn.execute("ALTER TABLE projection_seen ADD COLUMN run_key TEXT")

    def _connect(self):
        conn = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        conn.row_factory = sqlite3.Row
        return conn

    def _rows(self, sql, args=()):
        with closing(self._connect()) as conn:
            return [dict(row) for row in conn.execute(sql, args).fetchall()]

    def _write(self, sql, args=()):
        with closing(self._connect()) as conn:
            conn.execute("BEGIN IMMEDIATE")
            count = conn.execute(sql, args).rowcount
            conn.execute("COMMIT")
        return count

    # --- run history and lock ------------------------------------------------------------------

    def acquire_run(self, run_key, logical_date, trigger, now, lease_seconds=LEASE_SECONDS):
        """Return acquired | takeover | duplicate | locked for a run key, atomically."""
        return self.acquire_run_owned(run_key, logical_date, trigger, now, lease_seconds)[0]

    def acquire_run_owned(self, run_key, logical_date, trigger, now, lease_seconds=LEASE_SECONDS):
        """(outcome, attempt): the attempt generation is the ownership token for the acquired run."""
        stamp = now.isoformat()
        with closing(self._connect()) as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM run_history WHERE run_key = ?", (run_key,)).fetchone()
            outcome = _lock_outcome(row, now, lease_seconds)
            if outcome == "acquired":
                conn.execute("INSERT INTO run_history (run_key, logical_date, trigger, started_at, status, attempts)"
                             " VALUES (?, ?, ?, ?, 'running', 1)", (run_key, logical_date.isoformat(), trigger, stamp))
            elif outcome == "takeover":
                conn.execute("UPDATE run_history SET status = 'running', trigger = ?, started_at = ?,"
                             " finished_at = NULL, attempts = attempts + 1 WHERE run_key = ?", (trigger, stamp, run_key))
            row = conn.execute("SELECT attempts FROM run_history WHERE run_key = ?", (run_key,)).fetchone()
            conn.execute("COMMIT")
        return outcome, row["attempts"] if row else None

    def owns_run(self, run_key, attempt):
        """True while this attempt generation still holds the running lock for the run key."""
        return bool(self._rows("SELECT run_key FROM run_history WHERE run_key = ? AND attempts = ?"
                               " AND status = 'running'", (run_key, attempt)))

    def finish_run(self, run_key, status, finished_at, summary, attempt=None):
        """Record the terminal status and summary; with an attempt, only while that attempt owns the run."""
        sql = "UPDATE run_history SET status = ?, finished_at = ?, summary = ? WHERE run_key = ?"
        args = [status, finished_at, json.dumps(summary, sort_keys=True), run_key]
        if attempt is not None:
            sql += " AND attempts = ? AND status = 'running'"
            args.append(attempt)
        return self._write(sql, tuple(args)) == 1

    def record_missed(self, run_key, logical_date, now_iso):
        """Insert a permanent 'missed' row for a day with no run (never overwrites a real run)."""
        self._write("INSERT OR IGNORE INTO run_history (run_key, logical_date, trigger, started_at, status)"
                    " VALUES (?, ?, 'schedule', ?, 'missed')", (run_key, logical_date.isoformat(), now_iso))

    def last_completed_day(self):
        """Latest logical date with a completed run, or None."""
        rows = self._rows("SELECT MAX(logical_date) AS day FROM run_history WHERE status = 'completed'")
        return date.fromisoformat(rows[0]["day"]) if rows and rows[0]["day"] else None

    def runs(self):
        """All run history rows ordered by logical date."""
        return self._rows("SELECT * FROM run_history ORDER BY logical_date, run_key")

    def completed_runs(self, logical_date):
        """Number of completed runs recorded for one logical day."""
        return len(self._rows("SELECT run_key FROM run_history WHERE logical_date = ? AND status = 'completed'",
                              (logical_date.isoformat(),)))

    # --- projection freshness ------------------------------------------------------------------

    def projection_seen(self, job):
        """True when a projection job ID was already accepted."""
        return bool(self._rows("SELECT job FROM projection_seen WHERE job = ?", (job,)))

    def projection_run(self, job):
        """Run key that accepted a projection job ('' when unknown), or None when never accepted."""
        rows = self._rows("SELECT run_key FROM projection_seen WHERE job = ?", (job,))
        return (rows[0]["run_key"] or "") if rows else None

    def max_state_revision(self):
        """Highest accepted core state revision, or None."""
        rows = self._rows("SELECT MAX(state_revision) AS rev FROM projection_seen")
        return rows[0]["rev"] if rows else None

    def record_projection(self, job, state_revision, logical_day, now_iso, run_key=None):
        """Remember an accepted projection job, its revision and the run that accepted it (kept on re-accept)."""
        self._write("INSERT INTO projection_seen (job, state_revision, logical_day, seen_at, run_key)"
                    " VALUES (?, ?, ?, ?, ?) ON CONFLICT(job) DO NOTHING",
                    (job, state_revision, logical_day, now_iso, run_key))

    # --- deliveries ----------------------------------------------------------------------------

    def gmail_delivery(self, delivery_key):
        """Gmail delivery record by key, or None."""
        rows = self._rows("SELECT * FROM gmail_deliveries WHERE delivery_key = ?", (delivery_key,))
        return rows[0] if rows else None

    def put_gmail_delivery(self, record):
        """Insert or update a Gmail delivery record (keys: delivery_key, run_key, eastern_date, item, ...)."""
        self._write("INSERT INTO gmail_deliveries (delivery_key, run_key, eastern_date, item, recipient, status,"
                    " message_id, error, updated_at) VALUES (:delivery_key, :run_key, :eastern_date, :item,"
                    " :recipient, :status, :message_id, :error, :updated_at) ON CONFLICT(delivery_key) DO UPDATE SET"
                    " run_key = excluded.run_key, status = excluded.status, message_id = excluded.message_id,"
                    " error = excluded.error, updated_at = excluded.updated_at", record)

    def gmail_deliveries(self):
        """All Gmail delivery records."""
        return self._rows("SELECT * FROM gmail_deliveries ORDER BY delivery_key")

    def calendar_event(self, item):
        """Stored stable calendar event for an item, or None."""
        rows = self._rows("SELECT * FROM calendar_events WHERE item = ?", (item,))
        return rows[0] if rows else None

    def put_calendar_event(self, record):
        """Insert or update the stable calendar event mapping for an item."""
        self._write("INSERT INTO calendar_events (item, event_key, event_id, event_date, active, updated_at)"
                    " VALUES (:item, :event_key, :event_id, :event_date, :active, :updated_at)"
                    " ON CONFLICT(item) DO UPDATE SET event_id = excluded.event_id, event_date = excluded.event_date,"
                    " active = excluded.active, updated_at = excluded.updated_at", record)

    def put_calendar_delivery(self, record):
        """Insert or update the per (Eastern date, item) calendar action record."""
        self._write("INSERT OR REPLACE INTO calendar_deliveries (eastern_date, item, run_key, event_key, action,"
                    " status, error, updated_at) VALUES (:eastern_date, :item, :run_key, :event_key, :action,"
                    " :status, :error, :updated_at)", record)

    def calendar_deliveries(self):
        """All calendar delivery records."""
        return self._rows("SELECT * FROM calendar_deliveries ORDER BY eastern_date, item")

    # --- pending Box logs ----------------------------------------------------------------------

    def add_pending_log(self, name, record, now_iso):
        """Keep a Box log record that could not be written yet."""
        self._write("INSERT OR REPLACE INTO pending_box_logs (name, record, created_at) VALUES (?, ?, ?)",
                    (name, json.dumps(record, sort_keys=True), now_iso))

    def pending_logs(self):
        """Pending Box log records as (name, record) pairs, oldest first."""
        rows = self._rows("SELECT name, record FROM pending_box_logs ORDER BY created_at, name")
        return [(row["name"], json.loads(row["record"])) for row in rows]

    def remove_pending_log(self, name):
        """Drop a pending Box log after it was written."""
        self._write("DELETE FROM pending_box_logs WHERE name = ?", (name,))


def _lock_outcome(row, now, lease_seconds):
    """Decide how a run key may proceed given its existing history row."""
    if row is None:
        return "acquired"
    if row["status"] == "completed":
        return "duplicate"
    if row["status"] == "running":
        started = datetime.fromisoformat(row["started_at"])
        if (now - started).total_seconds() < lease_seconds:
            return "locked"
    return "takeover"
