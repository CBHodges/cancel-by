"""Operational records: agent timeline events, notifier run reports, state revision and owner sessions."""

import json
from datetime import datetime


class OpsStore:
    """Timeline, notifier run reports, a monotonic state revision and server-side sessions."""

    def __init__(self, db, clock):
        self.db = db
        self.clock = clock

    def add_event(self, run_id, step, status, mode, detail):
        """Append one timeline event for a run; returns its sequence number."""
        with self.db.transaction():
            row = self.db.conn.execute("SELECT COALESCE(MAX(seq), 0) AS s FROM timeline WHERE run_id=?",
                                       (run_id,)).fetchone()
            seq = row["s"] + 1
            self.db.conn.execute("INSERT INTO timeline(run_id, seq, step, status, mode, detail_json, at) "
                                 "VALUES (?,?,?,?,?,?,?)",
                                 (run_id, seq, step, status, mode, json.dumps(detail, sort_keys=True),
                                  self.clock.stamp()))
        return seq

    def events(self, run_id, after=0):
        """Timeline events for a run after a sequence number."""
        rows = self.db.query("SELECT seq, step, status, mode, detail_json, at FROM timeline WHERE run_id=? AND seq>? "
                             "ORDER BY seq", (run_id, after))
        for row in rows:
            row["detail"] = json.loads(row.pop("detail_json"))
        return rows

    def latest_run_id(self):
        """Most recent run id with timeline events, or None."""
        rows = self.db.query("SELECT run_id FROM timeline ORDER BY id DESC LIMIT 1")
        return rows[0]["run_id"] if rows else None

    def record_notifier_run(self, report):
        """Store a notifier run report (idempotent per run key)."""
        self.db.execute("INSERT INTO notifier_runs(run_key, logical_date, status, trigger, finished_at) VALUES "
                        "(?,?,?,?,?) ON CONFLICT(run_key) DO UPDATE SET status=excluded.status, "
                        "trigger=excluded.trigger, finished_at=excluded.finished_at",
                        (report["run_key"], report["logical_date"], report["status"], report["trigger"],
                         report["finished_at"]))

    def last_successful_run(self):
        """Latest completed morning run report, or None (dashboard indicator)."""
        rows = self.db.query("SELECT * FROM notifier_runs WHERE status='completed' ORDER BY logical_date DESC, "
                             "finished_at DESC LIMIT 1")
        return rows[0] if rows else None

    def bump_revision(self):
        """Increment and return the state revision used by reminder projections."""
        with self.db.transaction():
            row = self.db.conn.execute("SELECT value FROM meta WHERE key='state_revision'").fetchone()
            value = int(row["value"]) + 1 if row else 1
            self.db.conn.execute("INSERT INTO meta(key, value) VALUES ('state_revision', ?) ON CONFLICT(key) "
                                 "DO UPDATE SET value=excluded.value", (str(value),))
        return value

    def revision(self):
        """Current state revision (at least 1)."""
        rows = self.db.query("SELECT value FROM meta WHERE key='state_revision'")
        return int(rows[0]["value"]) if rows else 1

    def get_json(self, key, default=None):
        """JSON value stored under a meta key."""
        rows = self.db.query("SELECT value FROM meta WHERE key=?", (key,))
        return json.loads(rows[0]["value"]) if rows else default

    def put_json(self, key, value):
        """Store a JSON value under a meta key."""
        self.db.execute("INSERT INTO meta(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET "
                        "value=excluded.value", (key, json.dumps(value, sort_keys=True)))

    def put_session(self, token_sha256, csrf, expires_at):
        """Store a session by token hash (the raw token is never stored)."""
        self.db.execute("INSERT INTO sessions(token_sha256, csrf, created_at, expires_at) VALUES (?,?,?,?)",
                        (token_sha256, csrf, self.clock.stamp(), expires_at))

    def session(self, token_sha256):
        """Session row by token hash, or None."""
        rows = self.db.query("SELECT * FROM sessions WHERE token_sha256=?", (token_sha256,))
        return rows[0] if rows else None

    def delete_session(self, token_sha256):
        """Logout: remove the session."""
        self.db.execute("DELETE FROM sessions WHERE token_sha256=?", (token_sha256,))

    def purge_expired_sessions(self, now):
        """Delete every session whose expiry is at or before ``now`` (aware datetime) or unreadable."""
        rows = self.db.query("SELECT token_sha256, expires_at FROM sessions")
        stale = [(row["token_sha256"],) for row in rows if _expired(row["expires_at"], now)]
        if stale:
            with self.db.transaction():
                self.db.conn.executemany("DELETE FROM sessions WHERE token_sha256=?", stale)
        return len(stale)


def _expired(expires_at, now):
    try:
        return datetime.fromisoformat(expires_at) <= now
    except (TypeError, ValueError):
        return True  # a corrupt expiry can never keep a session alive
