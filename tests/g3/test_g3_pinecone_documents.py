"""Gate G3: Pinecone documents API through the Sprites gateway and isolated live demo search."""

import json

import httpx

from cancelby_core import partners
from cancelby_core.connectors import gateway
from cancelby_core.connectors.pinecone_connector import PineconeConnector
from cancelby_core.settings import from_env
from web_support import build, login

BASE = "http://sprite.internal/v1/gateway/pinecone/example-conn"
RECORD = {"item_id": "PRIVATE-1", "vendor": "Private Owner Vendor", "quotes": ["Private notice is 30 days."],
          "status": "Verified", "renewal_date": "2027-02-15", "cancel_by": "2027-01-16"}


def _gateway():
    seen = []
    store = {}

    def handler(request):
        seen.append(request)
        parts = request.url.path.split("/")
        if "/records/" in request.url.path:
            return httpx.Response(403, json={"error": "endpoint is not supported by the Pinecone connector"})
        assert request.headers["x-pinecone-api-version"] == "2026-10"
        assert "/indexes/" in request.url.path
        namespace, action = parts[-3], parts[-1]
        body = json.loads(request.content)
        docs = store.setdefault(namespace, {})
        if action == "upsert":
            for doc in body["documents"]:
                docs[doc["_id"]] = doc
            return httpx.Response(202, json={"upserted_count": len(body["documents"])})
        assert body["score_by"][0]["type"] == "embed"
        assert body["score_by"][0]["fields"] == ["text"]
        matches = [dict(doc, _score=0.8) for doc in list(docs.values())[:body["top_k"]]]
        return httpx.Response(200, json={"matches": matches, "namespace": namespace})

    return httpx.Client(transport=httpx.MockTransport(handler)), seen, store


def test_documents_upsert_and_semantic_search():
    http, seen, _ = _gateway()
    connector = PineconeConnector(BASE, index="cancelby-clauses", client=http)
    answer = connector.ask("When do I cancel?", [RECORD], top_k=3)
    assert answer["mode"] == "live_pinecone"
    assert answer["matches"][0]["item_id"] == "PRIVATE-1"
    assert answer["matches"][0]["quote"] == "Private notice is 30 days."
    assert str(seen[0].url) == f"{BASE}/indexes/cancelby-clauses/namespaces/contracts/documents/upsert"
    assert str(seen[1].url) == f"{BASE}/indexes/cancelby-clauses/namespaces/contracts/documents/search"
    connector.ask("Another question", [RECORD])
    assert sum(str(r.url).endswith("/upsert") for r in seen) == 1


def test_documents_batches_and_detects_gateway_routing():
    http, seen, store = _gateway()
    connector = PineconeConnector(BASE, index="another-index", client=http)
    records = [dict(RECORD, item_id=f"ITEM-{n}") for n in range(97)]
    assert connector.upsert(records) == 97
    assert connector.documents_api
    assert len(store["contracts"]) == 97
    batches = [json.loads(r.content)["documents"] for r in seen if str(r.url).endswith("/documents/upsert")]
    assert [len(batch) for batch in batches] == [96, 1]
    assert connector.search("notice")[0]["item_id"] == "ITEM-0"


def test_public_demo_uses_only_isolated_synthetic_documents(tmp_path):
    http, seen, store = _gateway()
    connector = PineconeConnector(BASE, index="cancelby-clauses", client=http)
    connector.upsert([RECORD])
    client, app, creds = build(tmp_path)
    app.state.pinecone = connector
    data = client.post("/api/demo/contracts/ask", json={"question": "earliest cancellation deadline"}).json()
    assert data["mode"] == "live_pinecone" and data["matches"]
    assert all(m["item_id"].startswith("DEMO-") for m in data["matches"])
    assert "Private Owner Vendor" not in json.dumps(data)
    assert "Live Pinecone Sprites Connector" in client.get("/demo").text
    run_id = client.post("/demo/api/runs", json={"scenario": "walking_skeleton"}).json()["run_id"]
    assert app.state.demo.wait(run_id)
    after = client.post("/api/demo/contracts/ask", json={"question": "earliest cancellation deadline"}).json()
    assert after["mode"] == "live_pinecone"
    assert all(m["item_id"].startswith("ITEM-") for m in after["matches"])
    assert len([ns for ns in store if ns.startswith("cancelby-demo-")]) == 2
    csrf = login(client, creds)
    owner = client.post("/api/contracts/ask", json={"question": "notice"}, headers=csrf).json()
    assert owner["mode"] == "live_pinecone"


def test_public_demo_falls_back_when_documents_api_fails(tmp_path):
    http = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(503, json={})))
    client, app, _ = build(tmp_path)
    app.state.pinecone = PineconeConnector(BASE, index="cancelby-clauses", client=http)
    data = client.post("/api/demo/contracts/ask", json={"question": "Ember Vale renewal"}).json()
    assert data["mode"] == "local_fallback" and data["matches"][0]["item_id"] == "DEMO-F05"


def test_live_connection_ids_use_discovered_internal_gateways(monkeypatch):
    listing = {"connections": [
        {"provider": "pinecone", "id": "other", "gateway_base_url": "http://sprite.internal/wrong"},
        {"provider": "pinecone", "id": "p1", "gateway_base_url": BASE},
        {"provider": "deepgram", "id": "d1", "gateway_base_url": "http://sprite.internal/v1/gateway/deepgram/d1"},
    ]}
    monkeypatch.setattr(gateway, "_run_list", lambda runner: json.dumps(listing))
    settings = from_env({"CANCELBY_MODE": "live", "PINECONE_INDEX": "cancelby-clauses"})
    env = {"PINECONE_CONNECTION_ID": "p1", "DEEPGRAM_CONNECTION_ID": "d1"}
    assert partners.default_pinecone(settings, env=env).base_url == BASE
    assert partners.default_deepgram(settings, env=env).base_url.endswith("/deepgram/d1")
    env["CANCELBY_PINECONE_GATEWAY_URL"] = "http://override.test/"
    assert partners.default_pinecone(settings, env=env).base_url == "http://override.test"
    env["SPRITES_GATEWAY_URL"] = "http://custom.test"
    assert partners.default_deepgram(settings, env=env).base_url == "http://custom.test/v1/gateway/deepgram/d1"


def test_earliest_deadline_orders_live_matches_and_cites_relevant_quote(tmp_path):
    http, _, _ = _gateway()
    client, app, _ = build(tmp_path)
    app.state.pinecone = PineconeConnector(BASE, index="cancelby-clauses", client=http)
    data = client.post("/api/demo/contracts/ask",
                       json={"question": "Which contract has the earliest cancellation deadline?", "top_k": 2}).json()
    assert data["mode"] == "live_pinecone"
    assert [m["cancel_by"] for m in data["matches"]] == ["2027-01-08", "2027-01-09"]
    assert data["matches"][0]["vendor"] == "Dune Orbit Demo Ltd."
    assert "2027-01-08" in data["matches"][0]["quote"]


def test_documents_retry_transient_failure_once():
    calls = []

    def handler(request):
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(503, json={})
        return httpx.Response(200, json={"matches": [dict(RECORD, _id="PRIVATE-1", _score=0.7)]})

    connector = PineconeConnector(BASE, index="cancelby-clauses",
                                  client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert connector.search("notice")[0]["item_id"] == "PRIVATE-1"
    assert len(calls) == 2
