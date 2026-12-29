"""Gate G3 (CB-01, CB-03): WorkOS sign-in fails closed on an empty allowlist and requires a verified email."""

from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from cancelby_core.startup import live_config_problems
from cancelby_core.web.auth import COOKIE
from web_support import build

OWNER = "owner@example.com"


def _app(tmp_path, allowed, user):
    client, app, _ = build(tmp_path)
    settings = app.state.settings
    settings.feature_workos, settings.workos_client_id, settings.workos_api_key = True, "client-id", "placeholder"
    settings.workos_redirect_uri = "http://testserver/auth/workos/callback"
    settings.workos_allowed_emails = tuple(allowed)
    app.state.workos_client = httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json={"user": user})))
    return client


def _callback(client):
    login = client.get("/auth/workos/login", follow_redirects=False)
    state = parse_qs(urlsplit(login.headers["location"]).query)["state"][0]
    return client.get(f"/auth/workos/callback?code=c&state={state}", follow_redirects=False)


def _signed_in(response):
    return any(c.startswith(f"{COOKIE}=") for c in response.headers.get_list("set-cookie"))


def test_verified_allowlisted_user_signs_in(tmp_path):
    response = _callback(_app(tmp_path, (OWNER,), {"email": "Owner@Example.com", "email_verified": True}))
    assert response.status_code == 303 and _signed_in(response)


def test_empty_allowlist_fails_closed(tmp_path):
    response = _callback(_app(tmp_path, (), {"email": OWNER, "email_verified": True}))
    assert response.status_code == 403 and not _signed_in(response)


@pytest.mark.parametrize("verified", [False, None, "true", "True", 1, "missing"])
def test_unverified_or_non_bool_email_verified_is_rejected(tmp_path, verified):
    user = {"email": OWNER} if verified == "missing" else {"email": OWNER, "email_verified": verified}
    response = _callback(_app(tmp_path, (OWNER,), user))
    assert response.status_code == 403 and not _signed_in(response)


def _live_env(**extra):
    env = {"CANCELBY_MODE": "live", "WORKOS_CLIENT_ID": "client-id", "WORKOS_API_KEY": "placeholder"}
    return dict(env, **extra)


def _workos_problems(env):
    none = lambda argv, **kw: SimpleNamespace(returncode=1, stdout=b"")  # noqa: E731 - no gateways found
    return [p for p in live_config_problems(env, runner=none) if "WORKOS" in p]


def test_startup_flags_empty_allowlist_when_workos_enabled():
    assert _workos_problems(_live_env()) and "placeholder" not in " ".join(_workos_problems(_live_env()))
    assert _workos_problems(_live_env(WORKOS_ALLOWED_EMAILS=" , ")) != []
    assert _workos_problems(_live_env(WORKOS_ALLOWED_EMAILS=OWNER)) == []
    assert _workos_problems(_live_env(FEATURE_WORKOS="off")) == []
    assert live_config_problems({"CANCELBY_MODE": "local", "WORKOS_CLIENT_ID": "x", "WORKOS_API_KEY": "y"}) == []
