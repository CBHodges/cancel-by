"""Gate G3: reader symlink-safe private temp files and per-client-IP login throttling."""

import base64
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from cancelby_core.web.auth import MAX_FAILURES, Sessions
from cancelby_core.web.client_ip import client_ip, parse_trusted
from cancelby_reader.errors import ReaderFailure
from cancelby_reader.safe_files import private_workdir, write_private
from web_support import build

ROOT = Path(__file__).resolve().parents[2]


def _symlink(link, target):
    try:
        os.symlink(target, link)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are not permitted on this platform/account")


def test_write_private_refuses_symlinked_file(tmp_path):
    victim = tmp_path / "victim.txt"
    victim.write_text("keep")
    _symlink(tmp_path / "page.pbm", victim)
    with pytest.raises(ReaderFailure):
        write_private(tmp_path / "page.pbm", b"overwrite")
    assert victim.read_text() == "keep"


def test_write_private_refuses_symlinked_directory(tmp_path):
    (tmp_path / "real").mkdir()
    _symlink(tmp_path / "link", tmp_path / "real")
    with pytest.raises(ReaderFailure):
        write_private(tmp_path / "link" / "input.pdf", b"x")


def test_write_private_creates_and_replaces_regular_files(tmp_path):
    with private_workdir() as work:
        path = write_private(Path(work) / "page.pbm", b"one")
        write_private(path, b"two")
        assert path.read_bytes() == b"two"
    assert not Path(work).exists()


def test_reader_cli_never_writes_into_its_working_directory(tmp_path):
    data = (ROOT / "fixtures/originals/F02_annual_contract.pdf").read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    request = {"version": "1.0", "job": "JOB-G3", "original_sha256": sha, "media_type": "application/pdf",
               "byte_length": len(data)}
    payload = json.dumps({"input": request, "content_base64": base64.b64encode(data).decode()}).encode()
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "SYSTEMROOT", "TEMP", "TMP")}
    env["PYTHONPATH"] = str(ROOT / "sprites" / "reader")
    done = subprocess.run([sys.executable, "-m", "cancelby_reader"], input=payload, cwd=tmp_path, env=env,
                          capture_output=True, timeout=120, check=False)
    assert json.loads(done.stdout)["result"]["job"] == "JOB-G3"
    assert list(tmp_path.iterdir()) == []


def test_throttle_is_per_client_ip():
    sessions = Sessions(ops=None, ttl_seconds=60)
    for _ in range(MAX_FAILURES):
        sessions.fail("203.0.113.9")
    assert sessions.throttled("203.0.113.9") and not sessions.throttled("198.51.100.7")


def _req(peer, xff=None):
    return SimpleNamespace(client=SimpleNamespace(host=peer), headers={"x-forwarded-for": xff} if xff else {})


def test_forwarded_header_is_trusted_only_from_trusted_proxies():
    trusted = parse_trusted("10.0.0.0/8, not-an-ip")
    assert client_ip(_req("203.0.113.9", "1.2.3.4")) == "203.0.113.9"
    assert client_ip(_req("203.0.113.9", "1.2.3.4"), trusted) == "203.0.113.9"
    assert client_ip(_req("10.1.2.3", "1.2.3.4, 10.9.9.9"), trusted) == "1.2.3.4"
    assert client_ip(_req("10.1.2.3", "6.6.6.6, 1.2.3.4"), trusted) == "1.2.3.4"
    assert client_ip(_req("10.1.2.3"), trusted) == "10.1.2.3"


def test_lockout_of_one_ip_does_not_lock_out_the_owner_elsewhere(tmp_path):
    client, app, creds = build(tmp_path, sync=False)
    app.state.sessions.failures["203.0.113.9"] = [time.monotonic()] * MAX_FAILURES
    assert client.post("/api/login", json={"password": creds["owner"]}).status_code == 200
