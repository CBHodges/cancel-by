"""Controller side of the Reader boundary: send input + bytes, validate the reply, restore the checkpoint.

Local mode runs the reader package in a separate process with a scrubbed environment (no keys, no
proxies) inside a fresh per-job workspace, then wipes the workspace and re-verifies the reader's
baseline fingerprint. Live mode targets the cancelby-reader Sprite and is not connected yet.
"""

import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from .. import contracts

READER_DIR = Path(__file__).resolve().parents[3] / "reader"
SAFE_ENV = ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LANG")


class ReaderBoundaryError(RuntimeError):
    """The reader reply broke the contract or did not match the request (job, hashes, spans)."""


class NotConnectedError(RuntimeError):
    """The live Reader Sprite is not configured."""


def fingerprint(package_dir):
    """Baseline fingerprint of the reader package (same algorithm as cancelby_reader.checkpoint)."""
    digest = hashlib.sha256()
    for path in sorted(Path(package_dir).glob("*.py")):
        digest.update(path.name.encode("utf-8") + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()


def check_reply(request, envelope):
    """Validate a reader envelope against the frozen contracts and the originating request."""
    result = envelope.get("result") if isinstance(envelope, dict) else None
    if not isinstance(result, dict):
        raise ReaderBoundaryError("reader reply has no result")
    name = "reader" if "text" in result else "failure"
    try:
        contracts.validate(name, result)
    except contracts.ContractError as exc:
        raise ReaderBoundaryError(str(exc)) from exc
    if result["job"] != request["job"] or result["original_sha256"] != request["original_sha256"]:
        raise ReaderBoundaryError("reader reply does not match the request job/hash (possible forgery)")
    if name == "reader":
        text = result["text"]
        if hashlib.sha256(text.encode("utf-8")).hexdigest() != result["artifact_sha256"]:
            raise ReaderBoundaryError("artifact_sha256 does not match the returned text")
        if any(not 0 <= s["start"] < s["end"] <= len(text) for s in result["spans"]):
            raise ReaderBoundaryError("reader span outside the text")
    return envelope


class LocalQuarantineReader:
    """Run each document through a fresh reader process and workspace, then restore the baseline."""

    mode = "local"

    def __init__(self, scratch_root, reader_dir=READER_DIR, timeout=120):
        self.scratch_root = Path(scratch_root)
        self.reader_dir = Path(reader_dir)
        self.timeout = timeout
        self.baseline = fingerprint(self.reader_dir / "cancelby_reader")
        self.resets = 0

    def _env(self):
        env = {k: os.environ[k] for k in SAFE_ENV if k in os.environ}
        env.update(PYTHONPATH=str(self.reader_dir), PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
        return env

    def _run(self, workspace, payload):
        proc = subprocess.run([sys.executable, "-m", "cancelby_reader"], input=payload, cwd=workspace,
                              env=self._env(), capture_output=True, timeout=self.timeout, check=False)
        return json.loads(proc.stdout.decode("utf-8"))

    def restore(self, workspace):
        """Checkpoint restore: wipe the job workspace and confirm the reader package is unchanged."""
        shutil.rmtree(workspace, ignore_errors=True)
        self.resets += 1
        return not Path(workspace).exists() and fingerprint(self.reader_dir / "cancelby_reader") == self.baseline

    def read(self, request, content, ocr_enabled):
        """Return (envelope, reset_ok). The workspace is restored after every file, including failures."""
        workspace = self.scratch_root / request["job"]
        shutil.rmtree(workspace, ignore_errors=True)
        workspace.mkdir(parents=True)
        payload = json.dumps({"input": request, "content_base64": base64.b64encode(content).decode("ascii"),
                              "ocr_enabled": bool(ocr_enabled)}).encode("utf-8")
        try:
            envelope = self._run(workspace, payload)
        except subprocess.TimeoutExpired:
            envelope = {"result": {"version": "1.0", "job": request["job"],
                                   "original_sha256": request["original_sha256"], "reason": "timeout"},
                        "diagnostics": {"ocr_invocations": 0}}
        finally:
            reset_ok = self.restore(workspace)
        return check_reply(request, envelope), reset_ok


class SpriteReader:
    """Live adapter: exec the reader inside the deny-all cancelby-reader Sprite, then restore its checkpoint.

    Commands come from the operator (CANCELBY_READER_EXEC / CANCELBY_READER_RESTORE, split on spaces),
    e.g. a `sprite exec` invocation; without both the reader is reported as not connected.
    """

    mode = "live"

    def __init__(self, exec_cmd=None, restore_cmd=None, timeout=180):
        self.exec_cmd = exec_cmd if exec_cmd is not None else os.environ.get("CANCELBY_READER_EXEC", "").split()
        self.restore_cmd = (restore_cmd if restore_cmd is not None
                            else os.environ.get("CANCELBY_READER_RESTORE", "").split())
        self.timeout = timeout

    def read(self, request, content, ocr_enabled):
        """Return (envelope, reset_ok) from the Reader Sprite; restore runs even when the read fails."""
        if not self.exec_cmd or not self.restore_cmd:
            raise NotConnectedError("Reader Sprite is not connected")
        payload = json.dumps({"input": request, "content_base64": base64.b64encode(content).decode("ascii"),
                              "ocr_enabled": bool(ocr_enabled)}).encode("utf-8")
        try:
            proc = subprocess.run(self.exec_cmd, input=payload, capture_output=True, timeout=self.timeout,
                                  check=False)
            envelope = json.loads(proc.stdout.decode("utf-8"))
        finally:
            restored = subprocess.run(self.restore_cmd, capture_output=True, timeout=self.timeout, check=False)
        return check_reply(request, envelope), restored.returncode == 0
