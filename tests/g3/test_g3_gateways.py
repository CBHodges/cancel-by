"""Gate G3: real Sprites gateway adapters (discovery, Box v2 API, Gemini generateContent) on recorded shapes."""

import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from cancelby_core.connectors import gateway
from cancelby_core.connectors.box import MAX_DOWNLOAD, SpritesBoxConnector
from cancelby_core.connectors.box_api import BoxGatewayClient, BoxTooLarge
from cancelby_core.extraction.gemini import (GeminiExtractor, GeminiResponseError, SpritesGeminiTransport,
                                             build_request, response_text)
from cancelby_notifier.box_log import SpritesBoxLogConnector

ROOT = Path(__file__).resolve().parents[2]
BASE = "http://sprite.internal/v1/gateway/box/TESTCONN"
GEM = "http://sprite.internal/v1/gateway/gemini/TESTCONN"
LISTING = {"available": ["box", "gemini"], "restricted": [], "feedback": {}, "connections": [
    {"provider": "box", "id": "c1", "gateway_base_url": BASE + "/", "access_policy": {}},
    {"provider": "gemini", "id": "c2", "gateway_base_url": GEM}]}


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)


def test_discovery_parses_plain_connectors_list_json():
    assert gateway.parse_connections(json.dumps(LISTING), "box") == BASE
    assert gateway.parse_connections(json.dumps(LISTING), "gemini") == GEM
    assert gateway.parse_connections(json.dumps(LISTING), "gmail") is None
    assert gateway.parse_connections("not json", "box") is None


def test_discovery_runs_plain_list_without_json_flag_and_env_overrides():
    seen = []

    def runner(argv, **_kw):
        seen.append(argv)
        return SimpleNamespace(returncode=0, stdout=json.dumps(LISTING).encode())
    assert gateway.discover("box", env={}, runner=runner) == BASE
    assert seen == [["sprite-env", "connectors", "list"]]
    assert gateway.discover("box", env={"CANCELBY_BOX_GATEWAY_URL": "http://x/"}, runner=runner) == "http://x"
    assert gateway.discover("box", env={"CANCELBY_GATEWAY_DISCOVERY": "off"}, runner=runner) is None
    failing = lambda argv, **kw: SimpleNamespace(returncode=2, stdout=b"")  # noqa: E731
    assert gateway.discover("gemini", env={}, runner=failing) is None


def test_box_listing_paginates_with_fields_and_recurses_subfolders():
    calls = []

    def handler(request):
        calls.append(request.url)
        folder, offset = request.url.path.split("/")[-2], int(request.url.params["offset"])
        assert request.url.params["fields"] == "id,name,size,sha1,modified_at"
        assert request.url.params["limit"] == "100"
        if folder == "SUB":
            return httpx.Response(200, json={"total_count": 1, "entries": [
                {"type": "file", "id": "9", "name": "deep.txt", "size": 5}]})
        entries = [{"type": "file", "id": str(offset + i), "name": f"f{offset + i}.txt", "size": 10}
                   for i in range(min(100, 150 - offset))]
        if offset == 0:
            entries[0] = {"type": "folder", "id": "SUB", "name": "scans"}
            entries[1] = {"type": "folder", "id": "EXP", "name": "cancel-by-exports"}
        return httpx.Response(200, json={"total_count": 150, "entries": entries, "offset": offset})
    box = SpritesBoxConnector(base_url=BASE, folder_id="ROOT", client=_client(handler))
    files = box.list_files()
    assert [c.params["offset"] for c in calls if "ROOT" in c.path] == ["0", "100"]
    assert len(files) == 149 and {"id": "9", "name": "deep.txt", "path": "scans/deep.txt", "size": 5} in files
    assert all("EXP" not in c.path for c in calls)


def test_box_download_follows_redirect_and_streams_under_cap():
    def handler(request):
        if request.url.path.endswith("/content"):
            return httpx.Response(302, headers={"location": "https://dl.boxcloud.test/blob"})
        return httpx.Response(200, content=b"hello")
    assert BoxGatewayClient(BASE, _client(handler)).download("42", MAX_DOWNLOAD) == b"hello"


def test_box_download_aborts_past_ten_mib_while_streaming():
    def chunks():
        for _ in range(11):
            yield b"\0" * (1024 * 1024)

    def handler(request):
        return httpx.Response(200, content=chunks())  # no content-length: the stream cap must trip
    with pytest.raises(BoxTooLarge):
        BoxGatewayClient(BASE, _client(handler)).download("42", MAX_DOWNLOAD)
    declared = lambda r: httpx.Response(200, headers={"content-length": str(MAX_DOWNLOAD + 1)}, content=b"x")  # noqa
    with pytest.raises(ValueError):
        BoxGatewayClient(BASE, _client(declared)).download("42", MAX_DOWNLOAD)


def test_box_listed_size_rejects_before_any_download():
    calls = []

    def handler(request):
        calls.append(request.url.path)
        return httpx.Response(200, json={"total_count": 1, "entries": [
            {"type": "file", "id": "7", "name": "huge.pdf", "size": MAX_DOWNLOAD + 1}]})
    box = SpritesBoxConnector(base_url=BASE, folder_id="ROOT", client=_client(handler))
    box.list_files()
    with pytest.raises(ValueError):
        box.download("7")
    assert not [p for p in calls if p.endswith("/content")]


def _upload_handler(seen, conflict=False):
    def handler(request):
        body = request.read()
        seen.append((request.url.path, body))
        if request.url.path.endswith("/upload/files/content") and conflict:
            return httpx.Response(409, json={"type": "error", "status": 409, "code": "item_name_in_use",
                                             "context_info": {"conflicts": {"type": "file", "id": "555"}}})
        return httpx.Response(201, json={"total_count": 1, "entries": [{"type": "file", "id": "555"}]})
    return handler


def test_box_upload_is_multipart_attributes_before_file_and_replaces_on_conflict():
    seen = []
    api = BoxGatewayClient(BASE, _client(_upload_handler(seen, conflict=True)))
    assert api.upload("123", "log.json", b'{"a": 1}') == "555"
    assert seen[0][0] == "/v1/gateway/box/TESTCONN/upload/files/content"
    assert seen[1][0] == "/v1/gateway/box/TESTCONN/upload/files/555/content"
    first = seen[0][1]
    assert first.index(b'name="attributes"') < first.index(b'name="file"')
    assert b'"parent": {"id": "123"}' in first


def test_notifier_box_log_uses_the_same_upload_api():
    seen = []
    log = SpritesBoxLogConnector(folder_id="LOGS", base_url=BASE, client=_client(_upload_handler(seen)))
    assert log.write("run.json", {"status": "completed"}) == "555"
    assert seen[0][0].endswith("/upload/files/content") and b'"id": "LOGS"' in seen[0][1]


@pytest.mark.parametrize("name", ["box_api.py", "gateway.py"])
def test_shared_gateway_modules_are_identical_in_core_and_notifier(name):
    core = (ROOT / "sprites/core/cancelby_core/connectors" / name).read_bytes()
    assert core == (ROOT / "sprites/notifier/cancelby_notifier" / name).read_bytes()


def test_gemini_request_targets_generate_content_with_structured_output():
    seen = []
    reply = {"candidates": [{"content": {"role": "model", "parts": [
        {"text": '{"candidates": []}', "thoughtSignature": "abc"}]}, "finishReason": "STOP"}],
        "modelVersion": "gemini-x", "usageMetadata": {}}

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=reply)
    extractor = GeminiExtractor(SpritesGeminiTransport(base_url=GEM, client=_client(handler)))
    assert extractor.model == "gemini-2.5-flash" and extractor.extract("doc") == []
    assert seen[0].url.path == "/v1/gateway/gemini/TESTCONN/v1beta/models/gemini-2.5-flash:generateContent"
    body = json.loads(seen[0].content)
    assert "model" not in body and body["systemInstruction"]["parts"][0]["text"]
    assert body["generationConfig"]["responseMimeType"] == "application/json"
    assert body["generationConfig"]["responseSchema"]["type"] == "OBJECT"


def test_gemini_response_parsing_rejects_empty_or_blocked_replies():
    assert response_text({"candidates": [{"content": {"parts": [{"text": "a"}, {"text": "b"}]}}]}) == "ab"
    assert response_text({"candidates": [{"content": {"parts": [{"text": "x", "thought": True},
                                                                  {"text": "y"}]}}]}) == "y"
    for bad in ({}, {"candidates": []}, {"candidates": [{"finishReason": "SAFETY"}]},
                {"candidates": [{"content": {"parts": [{"inlineData": {}}]}}]}):
        with pytest.raises(GeminiResponseError):
            response_text(bad)
    assert "model" in build_request("t", "m")  # routing metadata only; stripped by the transport
