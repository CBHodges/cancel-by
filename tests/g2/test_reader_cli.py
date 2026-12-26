"""cancelby-reader CLI, network guard and checkpoint helpers (run in real subprocesses)."""

import base64
import json
import os
import subprocess
import sys

import pytest

from cancelby_reader import checkpoint, netguard
from g2_support import ROOT, fixture_bytes, oracle
from reader_support import assert_contract, make_request

READER_DIR = ROOT / "sprites" / "reader"


def _env():
    env = {"PYTHONPATH": str(READER_DIR), "PATH": os.environ.get("PATH", "")}
    for name in ("SYSTEMROOT", "TEMP", "TMP"):
        if name in os.environ:
            env[name] = os.environ[name]
    return env


def _cli(stdin_bytes, workdir, *args):
    return subprocess.run([sys.executable, "-m", "cancelby_reader", *args], input=stdin_bytes, cwd=workdir,
                          env=_env(), capture_output=True, timeout=120, check=False)


def _payload(data, media, ocr=False):
    body = {"input": make_request(data, media, job="JOB-CLI"),
            "content_base64": base64.b64encode(data).decode("ascii"), "ocr_enabled": ocr}
    return json.dumps(body).encode("utf-8")


def test_cli_round_trip_f05_is_contract_valid_json_only(tmp_path):
    done = _cli(_payload(fixture_bytes("F05"), "text/plain"), tmp_path)
    assert done.returncode == 0
    lines = done.stdout.decode("ascii").splitlines()
    assert len(lines) == 1
    envelope = json.loads(lines[0])
    assert assert_contract(envelope) == "reader"
    for quote in oracle("F05")["quotes"]:
        assert quote in envelope["result"]["text"]
    assert checkpoint.workspace_is_clean(tmp_path)


def test_cli_f14_ocr_leaves_workspace_clean(tmp_path):
    done = _cli(_payload(fixture_bytes("F14"), "application/pdf", ocr=True), tmp_path)
    envelope = json.loads(done.stdout)
    assert envelope["result"]["method"] == "ocr" and envelope["diagnostics"]["ocr_invocations"] == 1
    assert checkpoint.workspace_is_clean(tmp_path)


@pytest.mark.parametrize("stdin", [b"", b"{not json", b'{"input": {}}', b'{"input": {}, "content_base64": "@@"}'])
def test_cli_bad_stdin_returns_corrupt_failure(stdin, tmp_path):
    done = _cli(stdin, tmp_path)
    assert done.returncode == 0
    envelope = json.loads(done.stdout)
    assert assert_contract(envelope) == "failure" and envelope["result"]["reason"] == "corrupt"


def test_cli_fingerprint_matches_package_fingerprint(tmp_path):
    done = _cli(b"", tmp_path, "--fingerprint")
    assert json.loads(done.stdout) == {"fingerprint": checkpoint.package_fingerprint()}


def test_fingerprint_is_stable_and_detects_changes(tmp_path):
    first = checkpoint.package_fingerprint()
    assert first == checkpoint.package_fingerprint() and len(first) == 64
    for path in checkpoint.PACKAGE_DIR.glob("*.py"):
        (tmp_path / path.name).write_bytes(path.read_bytes())
    assert checkpoint.package_fingerprint(tmp_path) == first
    (tmp_path / "service.py").write_bytes(b"# tampered\n")
    assert checkpoint.package_fingerprint(tmp_path) != first


def test_network_guard_blocks_socket_in_reader_process(tmp_path):
    code = ("from cancelby_reader import netguard; netguard.install(); import socket\n"
            "try:\n    socket.create_connection(('127.0.0.1', 9), timeout=1)\n"
            "except PermissionError as exc:\n    print('BLOCKED', exc)\n")
    done = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, env=_env(), capture_output=True,
                          timeout=60, check=False)
    assert done.stdout.decode().startswith("BLOCKED")


@pytest.mark.parametrize("event", ["socket.connect", "socket.getaddrinfo", "urllib.Request", "http.client.connect"])
def test_network_audit_events_raise(event):
    with pytest.raises(PermissionError):
        netguard.audit_hook(event, ())


def test_non_network_audit_events_pass():
    assert netguard.audit_hook("open", ("x", "r", 0)) is None


def test_reset_workspace_wipes_job_files(tmp_path):
    (tmp_path / "input.pdf").write_bytes(b"x")
    (tmp_path / "nested").mkdir()
    (tmp_path / "nested" / "page.pbm").write_bytes(b"P4")
    assert not checkpoint.workspace_is_clean(tmp_path)
    assert checkpoint.reset_workspace(tmp_path) is True
    assert checkpoint.workspace_is_clean(tmp_path)


def test_missing_workspace_counts_as_clean(tmp_path):
    assert checkpoint.workspace_is_clean(tmp_path / "absent")


def test_reader_package_imports_no_network_or_key_modules():
    import ast
    banned = {"socket", "ssl", "http", "urllib", "requests", "httpx", "sqlite3", "fastapi", "google", "PIL"}
    for path in checkpoint.PACKAGE_DIR.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else (
                [node.module or ""] if isinstance(node, ast.ImportFrom) and not node.level else [])
            assert not {n.split(".")[0] for n in names} & banned, path.name
