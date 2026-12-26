"""Calendar web routes: tokenized feed auth, persistence, owner .ics download, dashboard links, log redaction."""

import logging
import re

from cancelby_core.calendar_feed import feed_token
from cancelby_core.pipeline import runs
from cancelby_core.storage.db import Database
from cancelby_core.web import log_redact
from cancelby_core.web.app import create_app
from core_support import FILES, FIXTURES, by_source, make_agent
from web_support import build, login

FEED = re.compile(r'id="feed-url"[^>]*value="(?P<url>[^"]+)"')


def _feed_path(client):
    url = FEED.search(client.get("/").text).group("url")
    return url, url[url.index("/calendar/"):]


def _token(app):
    return feed_token.ensure_token(app.state.agent.ops)


def test_valid_token_returns_text_calendar_without_login(tmp_path):
    client, app, creds = build(tmp_path, ids=("F05", "F11"), as_of="2027-01-09")
    response = client.get(f"/calendar/{_token(app)}.ics")
    assert response.status_code == 200
    assert response.headers["content-type"] == "text/calendar; charset=utf-8"
    assert response.text.startswith("BEGIN:VCALENDAR\r\n") and response.text.count("BEGIN:VEVENT") == 1
    assert "DTSTART;VALUE=DATE:20270116" in response.text


def test_wrong_or_malformed_token_gets_404(tmp_path):
    client, app, _ = build(tmp_path, ids=("F05",), as_of="2027-01-09")
    token = _token(app)
    for bad in ("wrong", token[:-1], token + "x", token.upper() if token.upper() != token else "A" * 43, "%00"):
        response = client.get(f"/calendar/{bad}.ics")
        assert response.status_code == 404 and "BEGIN:VCALENDAR" not in response.text
    assert client.get(f"/calendar/{token}.ics").status_code == 200


def test_token_check_is_constant_time(tmp_path, monkeypatch):
    client, app, _ = build(tmp_path, ids=("F05",), as_of="2027-01-09", sync=False)
    seen = []
    real = feed_token.hmac.compare_digest

    def spy(a, b):
        seen.append((len(a), len(b)))
        return real(a, b)
    monkeypatch.setattr(feed_token.hmac, "compare_digest", spy)
    client.get("/calendar/nope.ics")
    assert seen == [(32, 32)]  # digests of both sides: equal length regardless of the presented token


def test_token_is_high_entropy_and_persists_in_sqlite_across_restarts(tmp_path):
    db_path = tmp_path / "core.sqlite3"
    agent = make_agent(tmp_path, ["F05"], db=Database(db_path))
    create_app(agent.settings, agent=agent)
    token = feed_token.ensure_token(agent.ops)
    assert len(token) >= 43 and re.fullmatch(r"[A-Za-z0-9_\-]+", token)
    agent.db.close()
    again = make_agent(tmp_path, ["F05"], db=Database(db_path))
    create_app(again.settings, agent=again)
    assert feed_token.ensure_token(again.ops) == token


def test_existing_database_without_token_gets_one_on_boot(tmp_path):
    db_path = tmp_path / "old.sqlite3"
    old = Database(db_path)
    old.execute("INSERT INTO meta(key, value) VALUES ('state_revision', '7')")
    old.close()
    agent = make_agent(tmp_path, ["F05"], db=Database(db_path))
    assert not agent.db.query("SELECT 1 FROM meta WHERE key=?", (feed_token.META_KEY,))
    create_app(agent.settings, agent=agent)
    assert len(agent.db.query("SELECT value FROM meta WHERE key=?", (feed_token.META_KEY,))[0]["value"]) >= 43
    assert agent.ops.revision() == 7


def test_dashboard_shows_feed_url_once_and_public_pages_never_do(tmp_path):
    client, app, creds = build(tmp_path, ids=("F05",), as_of="2027-01-09")
    token = _token(app)
    for path in ("/demo", "/login", "/healthz", "/"):
        assert token not in client.get(path).text
    login(client, creds)
    url, path = _feed_path(client)
    assert token in url and url.endswith(".ics") and client.get(path).status_code == 200
    page = client.get("/").text
    assert page.count(token) == 1 and "From URL" in page and 'data-action="inbox-sync"' in page


def test_public_url_setting_builds_https_subscription_url(tmp_path):
    client, app, creds = build(tmp_path, ids=("F05",), as_of="2027-01-09")
    app.state.settings.public_url = "https://cancelby-core.example.dev/"
    login(client, creds)
    url, _ = _feed_path(client)
    assert url == f"https://cancelby-core.example.dev/calendar/{_token(app)}.ics"


def test_rotate_requires_csrf_and_invalidates_old_link(tmp_path):
    client, app, creds = build(tmp_path, ids=("F05",), as_of="2027-01-09")
    old = _token(app)
    csrf = login(client, creds)
    assert client.post("/api/calendar/rotate").status_code == 403
    new_url = client.post("/api/calendar/rotate", headers=csrf).json()["feed_url"]
    assert old not in new_url and client.get(f"/calendar/{old}.ics").status_code == 404
    assert client.get(new_url[new_url.index("/calendar/"):]).status_code == 200


def test_item_download_requires_owner_and_excludes_keep(tmp_path):
    client, app, creds = build(tmp_path, ids=("F05", "F11"), as_of="2027-01-09")
    f05, f11 = (by_source(app.state.agent, p)["id"] for p in ("F05", "F11"))
    assert client.get(f"/items/{f05}/calendar.ics").status_code == 401
    csrf = login(client, creds)
    response = client.get(f"/items/{f05}/calendar.ics")
    assert response.status_code == 200 and response.headers["content-type"] == "text/calendar; charset=utf-8"
    assert "attachment" in response.headers["content-disposition"]
    assert f"UID:cancelby-{f05}@cancelby.local" in response.text
    assert client.get(f"/items/{f11}/calendar.ics").status_code == 404
    assert client.post(f"/api/items/{f05}/decision", json={"decision": "keep", "expected_version": 0},
                       headers=csrf).status_code == 200
    assert client.get(f"/items/{f05}/calendar.ics").status_code == 404
    assert "BEGIN:VEVENT" not in client.get(f"/calendar/{_token(app)}.ics").text


def test_verified_cards_carry_google_and_ics_links_only_when_eligible(tmp_path):
    client, app, creds = build(tmp_path, ids=("F05", "F11"), as_of="2027-01-09")
    login(client, creds)
    rows = {r["company"]: r for r in client.get("/api/items").json()["items"]}
    verified = [r for r in rows.values() if r["calendar"]]
    assert len(verified) == 1 and verified[0]["deadline"] == "calculated"
    assert verified[0]["calendar"]["google_url"].startswith(
        "https://calendar.google.com/calendar/render?action=TEMPLATE&")
    page = client.get("/").text
    assert page.count("Add to Google Calendar") == 1 and page.count("Download .ics") == 1
    assert 'rel="noopener noreferrer"' in page
    item_page = client.get(f"/items/{verified[0]['item']}").text
    assert "Add to Google Calendar" in item_page and f"/items/{verified[0]['item']}/calendar.ics" in item_page


def test_feed_keeps_security_headers(tmp_path):
    client, app, _ = build(tmp_path, ids=("F05",), as_of="2027-01-09")
    response = client.get(f"/calendar/{_token(app)}.ics")
    assert response.headers["referrer-policy"] == "no-referrer" and "default-src 'self'" in \
        response.headers["content-security-policy"]


def test_access_log_redacts_feed_token(tmp_path, caplog):
    build(tmp_path, ids=(), sync=False)
    token = "S3cretFeedTokenValue_abcdefghijklmnopqrstuvwxyz0123"
    with caplog.at_level(logging.INFO, logger="uvicorn.access"):
        logging.getLogger("uvicorn.access").info('%s - "%s %s HTTP/%s" %d', "127.0.0.1:5000", "GET",
                                                 f"/calendar/{token}.ics", "1.1", 200)
        logging.getLogger("uvicorn.error").info(f"bad request /calendar/{token}.ics?x=1")
    assert token not in caplog.text and "/calendar/[redacted].ics" in caplog.text
    assert log_redact.redact(f"GET /calendar/{token}.ics") == "GET /calendar/[redacted].ics"


def test_feed_reflects_new_verified_deadlines_automatically(tmp_path):
    client, app, creds = build(tmp_path, ids=(), as_of="2027-01-09", sync=False)
    path = f"/calendar/{_token(app)}.ics"
    assert "BEGIN:VEVENT" not in client.get(path).text
    runs.upload(app.state.agent, (FIXTURES / FILES["F05"]).read_bytes(), "F05.txt")
    assert client.get(path).text.count("BEGIN:VEVENT") == 1
