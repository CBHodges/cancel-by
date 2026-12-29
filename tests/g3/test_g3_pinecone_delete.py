"""Gate G3 (CB-10): deleting an owner contract also removes its vector from Pinecone (best effort)."""

import json

import httpx

from cancelby_core.connectors.pinecone_connector import PineconeConnector
from web_support import build, login

BASE = "http://gateway.test/v1/gateway/pinecone/example-conn"


class Recorder:
    """Stand-in Pinecone connector that records delete calls (optionally failing)."""

    def __init__(self, fail=False):
        self.deleted, self.fail = [], fail

    def delete_contract(self, item_id):
        self.deleted.append(item_id)
        if self.fail:
            raise RuntimeError("pinecone down")
        return 1

    def index_records(self, records):
        return len(records)


def _http():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={})
    return httpx.Client(transport=httpx.MockTransport(handler)), seen


def _owner(tmp_path, pinecone):
    client, app, creds = build(tmp_path)
    app.state.pinecone = pinecone
    csrf = login(client, creds)
    return client, app, csrf, client.get("/api/items").json()["items"][0]["item"]


def test_delete_route_removes_the_items_vector(tmp_path):
    recorder = Recorder()
    client, _, csrf, item = _owner(tmp_path, recorder)
    assert client.delete(f"/api/items/{item}", headers=csrf).status_code == 200
    assert recorder.deleted == [item]


def test_pinecone_failure_or_disabled_flag_never_breaks_local_delete(tmp_path):
    failing = Recorder(fail=True)
    client, app, csrf, item = _owner(tmp_path, failing)
    assert client.delete(f"/api/items/{item}", headers=csrf).status_code == 200 and failing.deleted == [item]
    assert all(r["item"] != item for r in client.get("/api/items").json()["items"])
    off = Recorder()
    client, app, csrf, item = _owner(tmp_path / "off", off)
    app.state.settings.feature_pinecone = False
    assert client.delete(f"/api/items/{item}", headers=csrf).status_code == 200 and off.deleted == []


def test_legacy_delete_posts_ids_and_namespace():
    http, seen = _http()
    assert PineconeConnector(BASE, client=http).delete_contract("ITEM-A") == 1
    assert str(seen[0].url) == f"{BASE}/vectors/delete"
    assert json.loads(seen[0].content) == {"ids": ["ITEM-A"], "namespace": "contracts"}
    assert seen[0].headers["x-pinecone-api-version"] == "2025-01"


def test_documents_index_delete_and_local_mode_noop():
    http, seen = _http()
    connector = PineconeConnector(BASE, index="cancelby-clauses", client=http)
    connector._indexed["contracts"] = "digest"
    assert connector.delete_vectors(["ITEM-B", "ITEM-A", "ITEM-A", ""]) == 2
    assert seen[0].url.path.endswith("/indexes/cancelby-clauses/namespaces/contracts/documents/delete")
    assert json.loads(seen[0].content) == {"ids": ["ITEM-A", "ITEM-B"]} and "contracts" not in connector._indexed
    assert PineconeConnector("").delete_contract("ITEM-A") == 0
