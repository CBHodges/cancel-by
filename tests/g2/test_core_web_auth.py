"""T_IX_AUTHZ / T_XI_WEB / T_III_AUTH: owner login, sessions, CSRF, notifier bearer and security headers."""

import pytest

from cancelby_core.web.auth import COOKIE, hash_password, verify_password
from web_support import bearer, build, login


@pytest.fixture
def web(tmp_path):
    return build(tmp_path)


def test_password_hash_round_trip_and_rejects_wrong():
    stored = hash_password("correct horse", iterations=1000)
    assert verify_password("correct horse", stored) and not verify_password("wrong horse", stored)
    assert not verify_password("x", "garbage") and "correct horse" not in stored


@pytest.mark.parametrize("path", ["/api/items", "/api/timeline", "/api/items/ITEM-X"])
def test_owner_api_requires_login(web, path):
    assert web[0].get(path).status_code == 401


def test_dashboard_redirects_anonymous_visitors_to_login(web):
    response = web[0].get("/", follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/login"


def test_wrong_password_rejected(web):
    assert web[0].post("/api/login", json={"password": web[2]["owner"] + "x"}).status_code == 401


def test_login_throttled_after_repeated_failures(web):
    for _ in range(10):
        web[0].post("/api/login", json={"password": "nope"})
    assert web[0].post("/api/login", json={"password": web[2]["owner"]}).status_code == 429


def test_session_cookie_is_httponly_and_strict(web):
    response = web[0].post("/api/login", json={"password": web[2]["owner"]})
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert web[2]["owner"] not in response.text


def test_login_not_configured_returns_503(tmp_path):
    client, app, _ = build(tmp_path)
    app.state.settings.owner_password_hash = None
    assert client.post("/api/login", json={"password": "x"}).status_code == 503


def test_state_change_without_csrf_is_forbidden(web):
    client, _, creds = web
    login(client, creds)
    item = client.get("/api/items").json()["items"][0]["item"]
    response = client.post(f"/api/items/{item}/decision", json={"decision": "keep", "expected_version": 0})
    assert response.status_code == 403


def test_state_change_with_wrong_csrf_is_forbidden(web):
    client, _, creds = web
    login(client, creds)
    item = client.get("/api/items").json()["items"][0]["item"]
    response = client.post(f"/api/items/{item}/decision", json={"decision": "keep", "expected_version": 0},
                           headers={"X-CSRF-Token": "forged"})
    assert response.status_code == 403


def test_logout_ends_session(web):
    client, _, creds = web
    headers = login(client, creds)
    assert client.post("/api/logout", headers=headers).status_code == 200
    client.cookies.clear()
    assert client.get("/api/items").status_code == 401


def test_forged_session_cookie_rejected(web):
    client = web[0]
    client.cookies.set(COOKIE, "forged-token")
    assert client.get("/api/items").status_code == 401


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong"}, {"Authorization": "Basic abc"}])
def test_notifier_endpoints_require_the_notifier_token(web, headers):
    client = web[0]
    assert client.get("/api/notifier/projection?logical_day=2027-01-09", headers=headers).status_code == 401
    report = {"run_key": "morning-check:2027-01-09", "logical_date": "2027-01-09", "status": "completed",
              "trigger": "schedule", "finished_at": "2027-01-09T13:00:05Z"}
    assert client.post("/api/notifier/runs", json=report, headers=headers).status_code == 401


def test_owner_session_cannot_fetch_projection(web):
    client, _, creds = web
    login(client, creds)
    assert client.get("/api/notifier/projection?logical_day=2027-01-09").status_code == 401


def test_security_headers_on_every_response(web):
    for path in ("/login", "/demo", "/healthz"):
        headers = web[0].get(path).headers
        assert "default-src 'self'" in headers["content-security-policy"]
        assert headers["x-content-type-options"] == "nosniff" and headers["x-frame-options"] == "DENY"


def test_api_docs_are_not_exposed(web):
    for path in ("/docs", "/openapi.json", "/redoc"):
        assert web[0].get(path).status_code == 404


def test_notifier_token_valid_returns_projection(web):
    client, _, creds = web
    response = client.get("/api/notifier/projection?logical_day=2027-01-09", headers=bearer(creds))
    assert response.status_code == 200 and response.json()["logical_day"] == "2027-01-09"
    bad = client.get("/api/notifier/projection?logical_day=09-01-2027", headers=bearer(creds))
    assert bad.status_code == 422
