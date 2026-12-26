"""AgentMail inbox sync: mocked gateway, read-only GETs, attachment download, dedup, failures, not_connected."""

import httpx

from cancelby_core.calendar_feed import entries
from cancelby_core.connectors import gateway
from cancelby_core.connectors.agentmail_client import AgentMailClient
from cancelby_core.inbox.inbox_sync import SEEN_KEY, sync_inbox
from cancelby_core.web.app import create_app
from core_support import make_agent
from fastapi.testclient import TestClient
from inbox_support import (CDN, GATEWAY, INBOX, FakeAgentMail, RecordingReader, fixture_bytes, fixture_text,
                           message)
from web_support import build, login


def _agent(tmp_path):
    reader = RecordingReader(tmp_path / "q")
    return make_agent(tmp_path, [], as_of="2027-01-09", reader=reader), reader


def _contract_mail():
    pdf = fixture_bytes("F02_annual_contract.pdf")
    msgs = {"m1": message("m1", text="Please see the attached agreement.",
                          attachments=[("a1", "agreement.pdf", "application/pdf", len(pdf))]),
            "m2": message("m2", text=fixture_text("F05_thirty_days.txt"))}
    return FakeAgentMail(msgs, {"a1": pdf})


def test_sync_ingests_attachments_and_bodies_through_quarantine(tmp_path):
    agent, reader = _agent(tmp_path)
    fake = _contract_mail()
    summary = sync_inbox(agent, fake.client(), agent.timeline())
    assert summary["status"] == "ok" and summary["messages"] == 2 and summary["ingested"] == 2
    assert reader.media == ["application/pdf", "text/plain"] and reader.resets == 2
    assert {e["date"].isoformat() for e in entries.all_entries(agent)} == {"2027-08-01", "2027-01-16"}
    sources = {o["source"] for o in agent.db.query("SELECT source FROM occurrences")}
    assert sources == {"agentmail"}


def test_integration_is_read_only(tmp_path):
    agent, _ = _agent(tmp_path)
    fake = _contract_mail()
    sync_inbox(agent, fake.client(), agent.timeline())
    assert fake.requests and {r.method for r in fake.requests} == {"GET"}
    paths = [r.url.path for r in fake.requests if str(r.url).startswith(GATEWAY)]
    assert f"/v1/gateway/agentmail/TESTCONN/v0/inboxes/{INBOX}/messages/m1/attachments/a1" in paths
    assert any(str(r.url) == f"{CDN}/a1" for r in fake.requests)


def test_second_sync_skips_seen_messages_and_reads_new_ones(tmp_path):
    agent, reader = _agent(tmp_path)
    fake = _contract_mail()
    client = fake.client()
    sync_inbox(agent, client, agent.timeline())
    again = sync_inbox(agent, client, agent.timeline())
    assert again["messages"] == 0 and reader.calls == 2
    fake.messages["m3"] = message("m3", html="<p>" + fixture_text("F01_monthly.txt") + "</p>")
    third = sync_inbox(agent, client, agent.timeline())
    assert third["messages"] == 1 and len(agent.ops.get_json(SEEN_KEY)) == 3


def test_failed_message_stays_unseen_and_is_retried_without_duplicates(tmp_path):
    agent, reader = _agent(tmp_path)
    fake = _contract_mail()
    blobs = fake.blobs
    fake.blobs = {}
    first = sync_inbox(agent, fake.client(), agent.timeline())
    assert first["failed"] == 1 and f"{INBOX}/m1" not in agent.ops.get_json(SEEN_KEY)
    fake.blobs = blobs
    second = sync_inbox(agent, fake.client(), agent.timeline())
    assert second["messages"] == 1 and second["failed"] == 0
    assert len(agent.items.items()) == 2


def test_oversized_and_unsupported_attachments_are_skipped_before_download(tmp_path):
    agent, reader = _agent(tmp_path)
    msgs = {"m1": message("m1", text=fixture_text("F05_thirty_days.txt"),
                          attachments=[("big", "huge.pdf", "application/pdf", 11 * 1024 * 1024),
                                       ("doc", "terms.docx", "application/msword", 10)])}
    fake = FakeAgentMail(msgs, {})
    summary = sync_inbox(agent, fake.client(), agent.timeline())
    assert summary["failed"] == 0 and reader.media == ["text/plain"]
    assert not any("/attachments/" in r.url.path for r in fake.requests)
    parse = [e for e in agent.ops.events(summary["run_id"]) if e["step"] == "email_parse"][0]
    assert parse["detail"]["skipped"] == ["huge.pdf", "terms.docx"]


def test_not_connected_is_reported_cleanly(tmp_path):
    agent, reader = _agent(tmp_path)
    summary = sync_inbox(agent, AgentMailClient(base_url=""), agent.timeline())
    assert summary["status"] == "not_connected" and "AgentMail" in summary["message"]
    events = agent.ops.events(summary["run_id"])
    assert [(e["step"], e["status"]) for e in events] == [("inbox_watch", "not_connected")]
    assert reader.calls == 0


def test_gateway_error_is_reported_as_failed(tmp_path):
    agent, _ = _agent(tmp_path)
    broken = AgentMailClient(base_url=GATEWAY, client=httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(502))))
    summary = sync_inbox(agent, broken, agent.timeline())
    assert summary == {"status": "failed", "run_id": summary["run_id"], "error": "HTTPStatusError"}


def test_agentmail_gateway_discovery_and_env_override():
    listing = ('{"connections": [{"provider": "box", "gateway_base_url": "http://g/box/1"}, '
               '{"provider": "agentmail", "gateway_base_url": "http://g/agentmail/2/"}]}')
    assert gateway.parse_connections(listing, "agentmail") == "http://g/agentmail/2"
    assert gateway.discover("agentmail", {"CANCELBY_AGENTMAIL_GATEWAY_URL": "http://o/am/"}) == "http://o/am"
    assert gateway.discover("agentmail", {"CANCELBY_GATEWAY_DISCOVERY": "off"}) is None

    class Proc:
        returncode, stdout = 0, listing.encode()
    client = AgentMailClient(env={}, runner=lambda *a, **k: Proc())
    assert client.connected() and client.base_url() == "http://g/agentmail/2"


def test_inbox_sync_endpoint_requires_csrf_and_uses_the_connector(tmp_path):
    _, app, creds = build(tmp_path, ids=(), as_of="2027-01-09", sync=False)
    agent = app.state.agent
    client = TestClient(create_app(agent.settings, agent=agent, demo=app.state.demo,
                                   inbox=_contract_mail().client()))
    assert client.post("/api/inbox/sync").status_code == 401
    csrf = login(client, creds)
    assert client.post("/api/inbox/sync", headers={"X-CSRF-Token": "bad"}).status_code == 403
    body = client.post("/api/inbox/sync", headers=csrf).json()
    assert body["status"] == "ok" and body["messages"] == 2
    assert sum(1 for r in client.get("/api/items").json()["items"] if r["calendar"]) == 2


def test_inbox_sync_endpoint_reports_not_connected(tmp_path):
    client, app, creds = build(tmp_path, ids=(), sync=False)
    csrf = login(client, creds)
    body = client.post("/api/inbox/sync", headers=csrf).json()
    assert body["status"] == "not_connected" and body["run_id"]


def test_box_sync_also_polls_an_attached_inbox(tmp_path):
    _, app, creds = build(tmp_path, ids=("F05",), as_of="2027-01-09", sync=False)
    agent = app.state.agent
    client = TestClient(create_app(agent.settings, agent=agent, demo=app.state.demo,
                                   inbox=_contract_mail().client()))
    csrf = login(client, creds)
    client.post("/api/box/sync", headers=csrf)
    assert len(agent.items.items()) == 3
