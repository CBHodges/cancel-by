"""Gate G3: Pinecone "Ask Your Contracts" settings, records API client, local fallback, routes and UI."""

import json

import httpx
import pytest

from cancelby_core import partners
from cancelby_core.connectors import pinecone_fallback
from cancelby_core.connectors.pinecone_connector import PineconeConnector, ndjson
from cancelby_core.settings import from_env
from web_support import build, login

BASE = "http://gateway.test/v1/gateway/pinecone/example-conn"
RECORD = {"item_id": "ITEM-A", "vendor": "Ember Vale Demo Ltd.", "document": "F05_thirty_days.txt",
          "quotes": ["Cancellation notice must be received 30 calendar days before the renewal date."],
          "status": "Verified", "renewal_date": "2027-02-15", "cancel_by": "2027-01-16"}
OTHER = {"item_id": "ITEM-B", "vendor": "Aster Lantern Demo Ltd.", "quotes": ["Notice is 5 days."],
         "status": "Verified", "renewal_date": "2027-02-01", "cancel_by": "2027-01-27"}


def _recorder(reply=None, status=200):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(status, json=reply if reply is not None else {"upsertedCount": 1})
    return httpx.Client(transport=httpx.MockTransport(handler)), seen


def _owner(tmp_path, pinecone=None):
    client, app, creds = build(tmp_path)
    if pinecone is not None:
        app.state.pinecone = pinecone
    return client, app, login(client, creds)


def test_settings_defaults_env_and_flags():
    defaults = from_env({})
    assert defaults.feature_pinecone is True and defaults.flags["pinecone"] is True
    assert (defaults.pinecone_index, defaults.pinecone_namespace) == ("cancelby-contracts", "contracts")
    env = {"FEATURE_PINECONE": "0", "PINECONE_INDEX": "other", "CANCELBY_PINECONE_NAMESPACE": "ns1"}
    custom = from_env(env)
    assert custom.feature_pinecone is False and custom.flags["pinecone"] is False
    assert (custom.pinecone_index, custom.pinecone_namespace) == ("other", "ns1")
    assert from_env(dict(env, CANCELBY_PINECONE_INDEX="preferred")).pinecone_index == "preferred"


def test_local_mode_connects_only_through_overrides_or_connection_ids():
    settings = from_env({})
    assert partners.default_pinecone(settings, env={}).mode == "local_fallback"
    live = partners.default_pinecone(settings, env={"CANCELBY_PINECONE_GATEWAY_URL": BASE + "/"})
    assert live.base_url == BASE and live.mode == "live_pinecone"
    by_id = partners.default_pinecone(settings, env={"PINECONE_CONNECTION_ID": "example-id"})
    assert by_id.base_url == "https://api.sprites.dev/v1/gateway/pinecone/example-id"


def test_upsert_posts_ndjson_records_with_api_version():
    http, seen = _recorder()
    assert PineconeConnector(BASE, namespace="contracts", client=http).upsert([RECORD, {"vendor": "no id"}]) == 1
    request = seen[0]
    assert str(request.url) == f"{BASE}/records/namespaces/contracts/upsert"
    assert request.headers["x-pinecone-api-version"] == "2025-01"
    assert request.headers["content-type"] == "application/x-ndjson"
    lines = request.content.decode().strip().split("\n")
    row = json.loads(lines[0])
    assert len(lines) == 1 and row["_id"] == "ITEM-A" and row["cancel_by"] == "2027-01-16"
    assert set(row) == {"_id", "text", "item_id", "vendor", "cancel_by", "renewal_date", "quote", "status"}
    assert "Ember Vale" in row["text"] and row["quote"].startswith("Cancellation notice")


def test_search_sends_integrated_query_and_maps_hits():
    reply = {"result": {"hits": [{"_id": "ITEM-A", "_score": 0.91, "fields": {
        "vendor": "Ember Vale Demo Ltd.", "cancel_by": "2027-01-16", "renewal_date": "2027-02-15",
        "quote": "q", "status": "Verified", "text": "t"}}]}}
    http, seen = _recorder(reply)
    answer = PineconeConnector(BASE, client=http).ask("When do I cancel Ember?", [], top_k=3)
    body = json.loads(seen[0].content)
    assert str(seen[0].url).endswith("/records/namespaces/contracts/search")
    assert body["query"] == {"inputs": {"text": "When do I cancel Ember?"}, "top_k": 3}
    assert set(body["fields"]) == {"text", "item_id", "vendor", "cancel_by", "renewal_date", "quote", "status"}
    assert answer["mode"] == "live_pinecone" and answer["provider"] == "pinecone"
    assert answer["matches"][0] == {"item_id": "ITEM-A", "vendor": "Ember Vale Demo Ltd.", "cancel_by": "2027-01-16",
                                    "renewal_date": "2027-02-15", "status": "Verified", "quote": "q", "score": 0.91}


def test_gateway_errors_degrade_to_local_fallback_and_indexing_never_raises():
    http, _ = _recorder({"error": "down"}, status=500)
    connector = PineconeConnector(BASE, client=http)
    answer = connector.ask("Ember Vale notice", [RECORD, OTHER])
    assert answer["mode"] == "local_fallback" and answer["matches"][0]["item_id"] == "ITEM-A"
    assert connector.index_records([RECORD]) == 0
    assert PineconeConnector("").index_records([RECORD]) == 0


def test_local_fallback_is_deterministic_and_cited():
    first = pinecone_fallback.search("Which vendor renews 2027-02-15?", [OTHER, RECORD], top_k=5)
    assert first == pinecone_fallback.search("Which vendor renews 2027-02-15?", [OTHER, RECORD], top_k=5)
    assert first[0]["item_id"] == "ITEM-A" and first[0]["score"] > 0
    assert pinecone_fallback.search("zzz qqq", [RECORD]) == []
    assert "No stored contract" in pinecone_fallback.answer_for([])
    assert "cancel by 2027-01-16" in pinecone_fallback.answer_for(first)
    assert ndjson([RECORD]).endswith("\n")


def test_owner_ask_route_requires_login_and_csrf(tmp_path):
    client, _, _ = build(tmp_path)
    assert client.post("/api/contracts/ask", json={"question": "notice"}).status_code == 401
    client2, _, csrf = _owner(tmp_path / "b")
    assert client2.post("/api/contracts/ask", json={"question": "notice"}).status_code == 403
    response = client2.post("/api/contracts/ask", json={"question": "When must I cancel Ember Vale?"}, headers=csrf)
    data = response.json()
    assert response.status_code == 200 and data["mode"] == "local_fallback" and data["index"] == "cancelby-contracts"
    assert data["matches"][0]["vendor"] == "Ember Vale Demo Ltd." and data["matches"][0]["cancel_by"] == "2027-01-16"
    assert data["matches"][0]["quote"] and "Ember Vale" in data["answer"]


@pytest.mark.parametrize("question", ["", "   ", "x" * 501])
def test_ask_rejects_empty_or_long_questions(tmp_path, question):
    client, _, csrf = _owner(tmp_path)
    assert client.post("/api/contracts/ask", json={"question": question}, headers=csrf).status_code == 400
    assert client.post("/api/demo/contracts/ask", json={"question": question}).status_code == 400


def test_top_k_is_clamped(tmp_path):
    client, _, csrf = _owner(tmp_path)
    low = client.post("/api/contracts/ask", json={"question": "notice renewal", "top_k": 0}, headers=csrf).json()
    assert len(low["matches"]) == 1
    high = client.post("/api/demo/contracts/ask", json={"question": "Demo Ltd.", "top_k": 99}).json()
    assert 1 < len(high["matches"]) <= 10


def test_disabled_feature_returns_503_and_hides_card(tmp_path):
    client, app, csrf = _owner(tmp_path)
    app.state.settings.feature_pinecone = False
    assert client.post("/api/contracts/ask", json={"question": "notice"}, headers=csrf).status_code == 503
    assert client.post("/api/demo/contracts/ask", json={"question": "notice"}).status_code == 503
    assert "Ask Your Contracts" not in client.get("/").text


def test_owner_ask_uses_live_pinecone_when_attached(tmp_path):
    reply = {"result": {"hits": [{"_id": "ITEM-X", "_score": 0.5, "fields": {"vendor": "Live Vendor"}}]}}
    http, _ = _recorder(reply)
    client, _, csrf = _owner(tmp_path, PineconeConnector(BASE, client=http))
    data = client.post("/api/contracts/ask", json={"question": "anything"}, headers=csrf).json()
    assert data["mode"] == "live_pinecone" and data["matches"][0]["vendor"] == "Live Vendor"
    assert "Live Pinecone Sprites Connector" in client.get("/").text


def test_uploads_and_box_sync_index_owner_items_best_effort(tmp_path):
    http, seen = _recorder()
    client, _, csrf = _owner(tmp_path, PineconeConnector(BASE, client=http))
    note = b"Company: Example Index Ltd.\nThe next renewal date is 2027-03-01.\n"
    assert client.post("/api/uploads", content=note, headers=dict(csrf, **{"X-Filename": "n.txt"})).status_code == 200
    assert client.post("/api/box/sync", headers=csrf).status_code == 200
    upserts = [r for r in seen if str(r.url).endswith("/upsert")]
    assert len(upserts) == 2 and b"Example Index Ltd." in upserts[0].content
    failing, _ = _recorder({}, status=503)
    client2, _, csrf2 = _owner(tmp_path / "b", PineconeConnector(BASE, client=failing))
    assert client2.post("/api/box/sync", headers=csrf2).status_code == 200


def test_demo_ask_is_public_and_uses_fixture_then_run_items(tmp_path):
    client, app, _ = build(tmp_path)
    data = client.post("/api/demo/contracts/ask", json={"question": "Ember Vale renewal"}).json()
    assert data["mode"] == "local_fallback" and data["matches"][0]["item_id"] == "DEMO-F05"
    assert data["matches"][0]["cancel_by"] == "2027-01-16"
    run_id = client.post("/demo/api/runs", json={"scenario": "walking_skeleton"}).json()["run_id"]
    assert app.state.demo.wait(run_id)
    after = client.post("/api/demo/contracts/ask", json={"question": "Ember Vale renewal"}).json()
    assert after["matches"][0]["item_id"].startswith("ITEM-") and after["matches"][0]["cancel_by"] == "2027-01-16"


def test_pages_render_ask_card_with_external_script(tmp_path):
    client, _, _ = _owner(tmp_path)
    for path in ("/", "/demo"):
        html = client.get(path).text
        assert "Ask Your Contracts" in html and "/static/cb_partners.js" in html and "Local Fallback" in html
        assert "onclick" not in html and "<script>" not in html
    assert 'data-ask-url="/api/demo/contracts/ask"' in client.get("/demo").text
    assert 'data-ask-url="/api/contracts/ask"' in client.get("/").text
