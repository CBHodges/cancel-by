"""Gate G3 (CB-14): expired session rows are purged on lookup and login, and every login rotates the session."""

from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit

import httpx

from cancelby_core.web.auth import COOKIE, Sessions, token_sha256
from web_support import build, login

OWNER = "owner@example.com"
NOW = datetime(2027, 1, 9, 12, 0, tzinfo=timezone.utc)


def _ops(tmp_path):
    _client, app, _creds = build(tmp_path, sync=False)
    return app.state.sessions.ops


def _hashes(ops):
    return {row["token_sha256"] for row in ops.db.query("SELECT token_sha256 FROM sessions")}


def _seed(ops):
    ops.put_session("expired", "c1", (NOW - timedelta(seconds=1)).isoformat())
    ops.put_session("edge", "c2", NOW.isoformat())
    ops.put_session("corrupt", "c3", "not-a-date")
    ops.put_session("valid", "c4", (NOW + timedelta(hours=1)).isoformat())


def test_purge_removes_expired_and_corrupt_rows_only(tmp_path):
    ops = _ops(tmp_path)
    _seed(ops)
    assert ops.purge_expired_sessions(NOW) == 3
    assert _hashes(ops) == {"valid"}
    assert ops.purge_expired_sessions(NOW) == 0 and _hashes(ops) == {"valid"}


def test_lookup_of_an_expired_session_deletes_its_row(tmp_path):
    ops = _ops(tmp_path)
    sessions = Sessions(ops, ttl_seconds=3600)
    past = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
    ops.put_session(token_sha256("stale-token"), "csrf", past)
    ops.put_session(token_sha256("other-stale"), "csrf", past)
    assert sessions.lookup("stale-token") is None
    assert _hashes(ops) == set()


def test_lookup_of_a_live_session_keeps_it(tmp_path):
    sessions = Sessions(_ops(tmp_path), ttl_seconds=3600)
    token, csrf = sessions.create()
    assert sessions.lookup(token)["csrf"] == csrf
    assert sessions.lookup(None) is None and sessions.lookup("unknown") is None


def test_create_sweeps_expired_rows(tmp_path):
    ops = _ops(tmp_path)
    ops.put_session("old", "c", (datetime.now(timezone.utc) - timedelta(days=1)).isoformat())
    ops.put_session("junk", "c", "")
    token, _csrf = Sessions(ops, ttl_seconds=3600).create()
    assert _hashes(ops) == {token_sha256(token)}


def test_password_login_rotates_the_prior_session(tmp_path):
    client, app, creds = build(tmp_path, sync=False)
    ops = app.state.sessions.ops
    login(client, creds)
    first = client.cookies.get(COOKIE)
    login(client, creds)
    second = client.cookies.get(COOKIE)
    assert first and second and first != second
    assert _hashes(ops) == {token_sha256(second)}
    assert app.state.sessions.lookup(first) is None


def test_failed_login_keeps_the_current_session(tmp_path):
    client, app, creds = build(tmp_path, sync=False)
    login(client, creds)
    current = client.cookies.get(COOKIE)
    assert client.post("/api/login", json={"password": "wrong"}).status_code == 401
    assert _hashes(app.state.sessions.ops) == {token_sha256(current)}


def _workos_client(tmp_path):
    client, app, _creds = build(tmp_path, sync=False)
    settings = app.state.settings
    settings.feature_workos, settings.workos_client_id, settings.workos_api_key = True, "client-id", "placeholder"
    settings.workos_redirect_uri = "http://testserver/auth/workos/callback"
    settings.workos_allowed_emails = (OWNER,)
    user = {"email": OWNER, "email_verified": True}
    app.state.workos_client = httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json={"user": user})))
    return client, app


def _workos_sign_in(client):
    start = client.get("/auth/workos/login", follow_redirects=False)
    state = parse_qs(urlsplit(start.headers["location"]).query)["state"][0]
    response = client.get(f"/auth/workos/callback?code=c&state={state}", follow_redirects=False)
    assert response.status_code == 303
    return client.cookies.get(COOKIE)


def test_workos_callback_rotates_the_prior_session(tmp_path):
    client, app = _workos_client(tmp_path)
    first = _workos_sign_in(client)
    second = _workos_sign_in(client)
    assert first and second and first != second
    assert _hashes(app.state.sessions.ops) == {token_sha256(second)}
