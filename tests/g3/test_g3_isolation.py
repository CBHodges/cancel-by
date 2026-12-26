"""Gate G3: per-document error isolation, live Reader exec/restore/fingerprint, demo pin and live config."""

import hashlib
import json
import subprocess
from types import SimpleNamespace

import httpx
import pytest

from cancelby_core.connectors.sprite_reader import NotConnectedError, SpriteReader, commands_from_env, parse_command
from cancelby_core.pipeline import runs
from cancelby_core.startup import live_config_problems
from cancelby_core.web.demo_pin import ManifestPinnedReader, UnpinnedDocument, pinned_hashes
from core_support import FIXTURES, InProcessReader, make_agent
from g2_support import fixture_bytes


class FlakyBox:
    """Wraps the simulated folder; the named file fails with a connector error."""

    def __init__(self, inner, bad, exc):
        self.inner, self.bad, self.exc, self.mode = inner, bad, exc, "simulated"

    def list_files(self):
        return self.inner.list_files()

    def download(self, file_id):
        if self.bad in file_id:
            raise self.exc
        return self.inner.download(file_id)

    def upload_json(self, *args):
        return self.inner.upload_json(*args)


@pytest.mark.parametrize("exc", [httpx.ConnectError("down"), httpx.ReadTimeout("slow"), KeyError("size"),
                                 subprocess.TimeoutExpired(["x"], 1)])
def test_one_failing_download_never_aborts_the_sync(tmp_path, exc):
    agent = make_agent(tmp_path, ["F05", "F11"], as_of="2027-01-09")
    agent.box = FlakyBox(agent.box, "F11", exc)
    events = agent.ops.events(runs.box_sync(agent))
    assert any(e["status"] == "failed" and e["detail"].get("stage") == "box_download" for e in events)
    assert any(e["step"] == "box_audit_log" and e["status"] == "ok" for e in events)
    assert any(i["result"]["date"] == "2027-01-16" for i in agent.items.items())


class TimeoutReader(InProcessReader):
    def read(self, request, content, ocr_enabled):
        raise subprocess.TimeoutExpired(["reader"], 1)


class HttpErrorExtractor:
    name, mode = "gemini-connector", "live"

    def extract(self, text):
        raise httpx.HTTPStatusError("429", request=httpx.Request("POST", "http://g"),
                                    response=httpx.Response(429))


def test_reader_timeout_and_gemini_http_error_are_per_document(tmp_path):
    agent = make_agent(tmp_path, ["F05"], reader=TimeoutReader(tmp_path / "q"))
    events = agent.ops.events(runs.box_sync(agent))
    assert any(e["step"] == "quarantine_read" and e["status"] == "failed" for e in events)
    assert any(e["step"] == "box_audit_log" for e in events)
    agent = make_agent(tmp_path / "b", ["F05"], extractor=HttpErrorExtractor())
    events = agent.ops.events(runs.box_sync(agent))
    assert any(e["step"] == "gemini_extraction" and e["status"] == "failed" for e in events)
    assert any(e["step"] == "box_audit_log" for e in events)


def _runner(log, finger="BASE", restore_rc=0, exec_reply=None):
    def run(argv, **kw):
        log.append(argv)
        if argv[0] == "restore":
            return SimpleNamespace(returncode=restore_rc, stdout=b"")
        if argv[-1] == "--fingerprint":
            return SimpleNamespace(returncode=0, stdout=json.dumps({"fingerprint": finger}).encode())
        if exec_reply == "timeout":
            raise subprocess.TimeoutExpired(argv, 1)
        return SimpleNamespace(returncode=0, stdout=json.dumps(exec_reply).encode())
    return run


def _request():
    return {"job": "JOB-1", "original_sha256": "a" * 64}


def _live(log, **kw):
    return SpriteReader(exec_cmd=["exec"], restore_cmd=["restore", "v2"], expected_fingerprint="BASE",
                        runner=_runner(log, **kw), env={}, retries=2, retry_delay=0)


def test_sprite_reader_restore_is_reported_only_when_fingerprint_matches():
    log = []
    envelope, ok = _live(log, exec_reply="timeout").read(_request(), b"x", False)
    assert envelope["result"]["reason"] == "timeout" and ok is True
    assert log[1] == ["restore", "v2"] and log[2] == ["exec", "--fingerprint"]
    assert _live([], exec_reply="timeout", finger="TAMPERED").read(_request(), b"x", False)[1] is False
    assert _live([], exec_reply="timeout", restore_rc=1).read(_request(), b"x", False)[1] is False


def test_sprite_reader_requires_full_configuration_and_never_falls_back():
    with pytest.raises(NotConnectedError):
        SpriteReader(exec_cmd=["exec"], restore_cmd=["restore"], env={}).read(_request(), b"x", False)
    assert parse_command('["a b", "c"]') == ["a b", "c"] and parse_command("a 'b c'") == ["a", "b c"]
    exec_cmd, restore_cmd, finger = commands_from_env({"CANCELBY_READER_SPRITE": "cancelby-reader",
                                                        "CANCELBY_READER_CHECKPOINT": "v2"})
    assert exec_cmd[:4] == ["sprite-env", "sprite", "exec", "cancelby-reader"]
    assert restore_cmd == ["sprite-env", "sprite", "restore", "cancelby-reader", "v2"]
    assert finger[-1] == "--fingerprint"


def test_demo_reader_refuses_bytes_outside_the_fixture_manifest(tmp_path):
    pinned = ManifestPinnedReader(InProcessReader(tmp_path), pinned_hashes(FIXTURES))
    with pytest.raises(UnpinnedDocument):
        pinned.read(_request(), b"attacker supplied bytes", False)
    data = fixture_bytes("F05")
    request = {"job": "JOB-PIN", "original_sha256": hashlib.sha256(data).hexdigest()}
    assert pinned.read(request, data, False) is not None


def test_live_mode_refuses_to_start_with_missing_configuration():
    assert live_config_problems({"CANCELBY_MODE": "local"}) == []
    none = lambda argv, **kw: SimpleNamespace(returncode=1, stdout=b"")  # noqa: E731
    problems = live_config_problems({"CANCELBY_MODE": "live", "CANCELBY_AS_OF": "2027-01-01"}, runner=none)
    text = " ".join(problems)
    for name in ("CANCELBY_OWNER_PASSWORD_HASH", "CANCELBY_AS_OF", "box gateway", "gemini gateway", "reader"):
        assert name in text
