"""Calendar feed token: a high-entropy secret persisted in SQLite meta, created once and compared in constant time.

The token is the only credential for the no-login subscription feed that Google Calendar polls, so it is
never logged, never put on public pages and can be rotated by the owner.
"""

import hashlib
import hmac
import secrets

META_KEY = "calendar_feed_token"
TOKEN_BYTES = 32  # 256 bits of entropy
MIN_LENGTH = 32


def _valid(value):
    return isinstance(value, str) and len(value) >= MIN_LENGTH


def ensure_token(ops):
    """Return the stored feed token, creating and persisting one on first boot (existing databases too)."""
    rows = ops.db.query("SELECT value FROM meta WHERE key=?", (META_KEY,))
    if rows and _valid(rows[0]["value"]):
        return rows[0]["value"]
    with ops.db.transaction():
        row = ops.db.conn.execute("SELECT value FROM meta WHERE key=?", (META_KEY,)).fetchone()
        if row is not None and _valid(row["value"]):
            return row["value"]
        token = secrets.token_urlsafe(TOKEN_BYTES)
        ops.db.conn.execute("INSERT INTO meta(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET "
                            "value=excluded.value", (META_KEY, token))
    return token


def rotate_token(ops):
    """Replace the feed token (old subscription URLs stop working); returns the new token."""
    token = secrets.token_urlsafe(TOKEN_BYTES)
    ops.db.execute("INSERT INTO meta(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET "
                   "value=excluded.value", (META_KEY, token))
    return token


def token_matches(ops, candidate):
    """Constant-time check of a presented token (digests make the comparison length-independent)."""
    stored = ensure_token(ops)
    presented = hashlib.sha256(str(candidate or "").encode("utf-8")).digest()
    expected = hashlib.sha256(stored.encode("utf-8")).digest()
    return hmac.compare_digest(presented, expected) and bool(candidate)
