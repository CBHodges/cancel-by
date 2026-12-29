"""Gate G3: optional WorkOS AuthKit sign-in (settings, authorize URL, code exchange, state cookie, allowlist)."""

import json
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from cancelby_core.settings import from_env
from cancelby_core.web import workos_auth
from cancelby_core.web.auth import COOKIE
from web_support import build

CLIENT_ID = "example-client-id"
API_KEY = "test-workos-placeholder"
ENV = {"WORKOS_CLIENT_ID": CLIENT_ID, "WORKOS_API_KEY": API_KEY}


def _workos(user=None, status=200):
    seen = []

    def handler(request):
        seen.append(request)
        body = {"user": user} if user is not None else {"error": "invalid_grant"}
        return httpx.Response(status, json=body)
    return httpx.Client(transport=httpx.MockTransport(handler)), seen


def _app(tmp_path, allowed=("owner@example.com",), user=None, status=200):
    client, app, creds = build(tmp_path)
    settings = app.state.settings
    settings.feature_workos, settings.workos_client_id, settings.workos_api_key = True, CLIENT_ID, API_KEY
    settings.workos_redirect_uri = "http://testserver/auth/workos/callback"
    settings.workos_allowed_emails = tuple(allowed)
    app.state.workos_client, seen = _workos(user if user is not None else {"email": "Owner@Example.com",
                                                                            "id": "user_example",
                                                                            "email_verified": True}, status)
    return client, app, seen


def _start(client):
    response = client.get("/auth/workos/login", follow_redirects=False)
    state = parse_qs(urlsplit(response.headers["location"]).query)["state"][0]
    return response, state


def test_settings_parse_and_auto_enable():
    assert from_env({}).feature_workos is False and from_env({}).flags["workos"] is False
    settings = from_env(dict(ENV, WORKOS_ALLOWED_EMAILS=" A@Example.com, b@example.com ,,",
                             WORKOS_REDIRECT_URI="https://app.example/auth/workos/callback"))
    assert settings.feature_workos is True and settings.flags["workos"] is True
    assert settings.workos_allowed_emails == ("a@example.com", "b@example.com")
    assert settings.workos_redirect_uri == "https://app.example/auth/workos/callback"
    assert from_env(dict(ENV, FEATURE_WORKOS="false")).feature_workos is False
    assert from_env({"WORKOS_CLIENT_ID": CLIENT_ID}).feature_workos is False
    assert API_KEY not in repr(settings)


def test_is_configured_requires_flag_and_both_values():
    settings = from_env(ENV)
    assert workos_auth.is_configured(settings)
    settings.workos_api_key = None
    assert not workos_auth.is_configured(settings)
    assert not workos_auth.is_configured(from_env(dict(ENV, FEATURE_WORKOS="0")))


def test_authorize_url_shape():
    url = workos_auth.build_authorize_url(from_env(ENV), "https://app.example/cb", "state-123")
    parts = urlsplit(url)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == "https://api.workos.com/user_management/authorize"
    assert parse_qs(parts.query) == {"client_id": [CLIENT_ID], "redirect_uri": ["https://app.example/cb"],
                                     "response_type": ["code"], "provider": ["authkit"], "state": ["state-123"]}


def test_exchange_code_success_and_errors():
    http, seen = _workos({"email": "owner@example.com", "id": "user_example"})
    user = workos_auth.exchange_code(from_env(ENV), "code-abc", client=http)
    assert user["email"] == "owner@example.com"
    assert str(seen[0].url) == "https://api.workos.com/user_management/authenticate"
    assert json.loads(seen[0].content) == {"client_id": CLIENT_ID, "client_secret": API_KEY,
                                           "grant_type": "authorization_code", "code": "code-abc"}
    for client in (_workos(None, 400)[0], _workos({"id": "no-email"})[0]):
        with pytest.raises(workos_auth.WorkOSAuthError) as caught:
            workos_auth.exchange_code(from_env(ENV), "bad", client=client)
        assert API_KEY not in str(caught.value)


def test_routes_404_when_not_configured(tmp_path):
    client, _, _ = build(tmp_path)
    assert client.get("/auth/workos/login", follow_redirects=False).status_code == 404
    assert client.get("/auth/workos/callback?code=c&state=s", follow_redirects=False).status_code == 404
    assert "/auth/workos/login" not in client.get("/login").text


def test_login_redirects_with_state_cookie(tmp_path):
    client, _, _ = _app(tmp_path)
    response, state = _start(client)
    assert response.status_code == 302 and response.headers["location"].startswith("https://api.workos.com/")
    cookie = response.headers["set-cookie"]
    assert f"cb_workos_state={state}" in cookie and "HttpOnly" in cookie and "samesite=lax" in cookie.lower()
    assert "Max-Age=600" in cookie and len(state) >= 24 and API_KEY not in response.headers["location"]


def test_callback_creates_owner_session(tmp_path):
    client, _, seen = _app(tmp_path)
    _, state = _start(client)
    response = client.get(f"/auth/workos/callback?code=code-abc&state={state}", follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/"
    cookies = response.headers.get_list("set-cookie")
    assert any(c.startswith(f"{COOKIE}=") and "HttpOnly" in c and "samesite=strict" in c.lower() for c in cookies)
    assert any(c.startswith("cb_workos_state=") and "Max-Age=0" in c for c in cookies)
    assert json.loads(seen[0].content)["code"] == "code-abc"
    dashboard = client.get("/")
    assert dashboard.status_code == 200 and "Signed in as owner" in dashboard.text


def test_callback_rejects_missing_or_mismatched_state(tmp_path):
    client, _, seen = _app(tmp_path)
    assert client.get("/auth/workos/callback?code=c&state=s", follow_redirects=False).status_code == 400
    _start(client)
    assert client.get("/auth/workos/callback?code=c&state=forged", follow_redirects=False).status_code == 403
    assert client.get("/auth/workos/callback?code=c", follow_redirects=False).status_code == 400
    assert seen == [] and client.get("/", follow_redirects=False).status_code == 303


def test_callback_enforces_allowlist_and_exchange_errors(tmp_path):
    client, _, _ = _app(tmp_path, allowed=("someone-else@example.com",))
    _, state = _start(client)
    assert client.get(f"/auth/workos/callback?code=c&state={state}", follow_redirects=False).status_code == 403
    allowed, _, _ = _app(tmp_path / "ok", allowed=("owner@example.com",))
    _, state = _start(allowed)
    assert allowed.get(f"/auth/workos/callback?code=c&state={state}", follow_redirects=False).status_code == 303
    failing, _, _ = _app(tmp_path / "fail", status=401)
    _, state = _start(failing)
    response = failing.get(f"/auth/workos/callback?code=c&state={state}", follow_redirects=False)
    assert response.status_code == 401 and API_KEY not in response.text


def test_login_page_shows_workos_next_to_password_and_demo(tmp_path):
    client, _, _ = _app(tmp_path)
    html = client.get("/login").text
    assert 'href="/auth/workos/login"' in html and "Sign in with WorkOS (Google / Microsoft / SSO)" in html
    assert 'id="login-form"' in html and 'href="/demo"' in html and API_KEY not in html
    assert client.get("/demo").status_code == 200
