"""Single-user owner auth: PBKDF2 password hashes, opaque server-side sessions, CSRF and notifier bearer."""

import hashlib
import hmac
import secrets
import time
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Request

COOKIE = "cb_session"
ITERATIONS = 310000
MAX_FAILURES = 10
FAILURE_WINDOW = 900
BASE_LOCKOUT = 60
MAX_TRACKED_IPS = 10000
MAX_FAILURES_KEPT = MAX_FAILURES * 2


def hash_password(password, salt=None, iterations=ITERATIONS):
    """Return 'pbkdf2_sha256$iterations$salt$hash' for an owner password."""
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), iterations).hex()
    return f"pbkdf2_sha256${iterations}${salt}${digest}"


def verify_password(password, stored):
    """Constant-time check of a password against a stored PBKDF2 hash."""
    try:
        scheme, iterations, salt, digest = stored.split("$")
        if scheme != "pbkdf2_sha256":
            return False
        candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), int(iterations))
    except (ValueError, AttributeError):
        return False
    return hmac.compare_digest(candidate.hex(), digest)


def token_sha256(token):
    """Hash used to store or compare opaque tokens."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class Sessions:
    """Server-side owner sessions keyed by token hash, plus a per-client-IP login failure throttle."""

    def __init__(self, ops, ttl_seconds):
        self.ops = ops
        self.ttl = ttl_seconds
        self.failures = {}

    def _recent(self, ip, now):
        cutoff = now - FAILURE_WINDOW
        recent = [t for t in self.failures.get(ip, []) if t > cutoff]
        if recent:
            self.failures[ip] = recent
        else:
            self.failures.pop(ip, None)
        return recent

    def throttled(self, ip="unknown"):
        """True while this client IP is locked out; the lockout doubles with each failure past the limit."""
        now = time.monotonic()
        recent = self._recent(ip, now)
        if len(recent) < MAX_FAILURES:
            return False
        backoff = min(BASE_LOCKOUT * 2 ** (len(recent) - MAX_FAILURES), FAILURE_WINDOW)
        return now - recent[-1] < backoff or len(recent) >= MAX_FAILURES * 2

    def prune(self, now=None):
        """Drop every IP whose failures have all aged out of the window; returns how many IPs remain."""
        cutoff = (time.monotonic() if now is None else now) - FAILURE_WINDOW
        for ip in [ip for ip, times in self.failures.items() if not times or times[-1] <= cutoff]:
            del self.failures[ip]
        return len(self.failures)

    def fail(self, ip="unknown"):
        """Record one failed login for a client IP (expired IPs pruned, table and per-IP history bounded)."""
        now = time.monotonic()
        if ip not in self.failures and len(self.failures) >= MAX_TRACKED_IPS:
            self.prune(now)
            while len(self.failures) >= MAX_TRACKED_IPS:
                self.failures.pop(next(iter(self.failures)))
        history = self._recent(ip, now) + [now]
        self.failures[ip] = history[-MAX_FAILURES_KEPT:]

    def create(self):
        """Return (raw token, csrf token) for a new session."""
        token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
        now = datetime.now(timezone.utc)
        self.ops.purge_expired_sessions(now)  # each login sweeps stale rows so they never accumulate
        expires = (now + timedelta(seconds=self.ttl)).isoformat()
        self.ops.put_session(token_sha256(token), csrf, expires)
        return token, csrf

    def lookup(self, token):
        """Session row for a raw token, or None when unknown or expired."""
        if not token:
            return None
        row = self.ops.session(token_sha256(token))
        if row is None:
            return None
        now = datetime.now(timezone.utc)
        if datetime.fromisoformat(row["expires_at"]) < now:
            self.ops.purge_expired_sessions(now)  # removes this row and any other stale ones
            return None
        return row

    def end(self, token):
        """Delete a session."""
        if token:
            self.ops.delete_session(token_sha256(token))


def require_owner(request: Request):
    """Dependency: a valid owner session, else 401."""
    session = request.app.state.sessions.lookup(request.cookies.get(COOKIE))
    if session is None:
        raise HTTPException(status_code=401, detail="owner login required")
    return session


def require_csrf(request: Request):
    """Dependency for state-changing owner routes: valid session AND matching X-CSRF-Token header."""
    session = require_owner(request)
    sent = request.headers.get("x-csrf-token", "")
    if not hmac.compare_digest(sent, session["csrf"]):
        raise HTTPException(status_code=403, detail="CSRF token missing or invalid")
    return session


def require_notifier(request: Request):
    """Dependency: bearer token whose SHA-256 matches the configured notifier token hash."""
    expected = request.app.state.settings.notifier_token_sha256
    header = request.headers.get("authorization", "")
    if not expected or not header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="notifier token required")
    if not hmac.compare_digest(token_sha256(header[len("Bearer "):]), expected):
        raise HTTPException(status_code=401, detail="notifier token invalid")
    return True
