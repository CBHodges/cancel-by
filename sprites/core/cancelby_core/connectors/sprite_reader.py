"""Live Reader adapter: run one job inside the deny-all cancelby-reader Sprite, restore, verify fingerprint.

Mechanism (keyless): the Sprites guest tool `sprite-env sprite exec|restore` on cancelby-core. It needs an
operator-granted privilege for core to exec on and restore cancelby-reader; no Fly/Sprites token is
stored on core. Commands come from CANCELBY_READER_EXEC / _RESTORE / _FINGERPRINT_CMD (JSON list or
shell-quoted string, never naive space splitting) or are derived from CANCELBY_READER_SPRITE +
CANCELBY_READER_CHECKPOINT. CANCELBY_READER_FINGERPRINT pins the baseline reported by
`python -m cancelby_reader --fingerprint` on the clean checkpoint. A restore counts as successful only
when the restore command succeeds AND the post-restore fingerprint matches. Without full configuration
the reader is 'not connected'; core never falls back to parsing live documents itself.
"""

import base64
import json
import os
import shlex
import subprocess
import time

DEFAULT_READER_DIR = "/home/sprite/cancelby/sprites/reader"


class NotConnectedError(RuntimeError):
    """The live Reader Sprite is not configured."""


def parse_command(value):
    """argv list from a JSON array or a shell-quoted string; [] when unset."""
    value = (value or "").strip()
    if value.startswith("["):
        parsed = json.loads(value)
        if not isinstance(parsed, list) or not all(isinstance(a, str) for a in parsed):
            raise ValueError("reader command must be a JSON list of strings")
        return parsed
    return shlex.split(value)


def commands_from_env(env):
    """(exec, restore, fingerprint) argv lists from explicit commands or the CANCELBY_READER_SPRITE shortcut."""
    exec_cmd = parse_command(env.get("CANCELBY_READER_EXEC"))
    restore_cmd = parse_command(env.get("CANCELBY_READER_RESTORE"))
    finger_cmd = parse_command(env.get("CANCELBY_READER_FINGERPRINT_CMD"))
    sprite = (env.get("CANCELBY_READER_SPRITE") or "").strip()
    checkpoint = (env.get("CANCELBY_READER_CHECKPOINT") or "").strip()
    if sprite:
        reader_dir = env.get("CANCELBY_READER_DIR") or DEFAULT_READER_DIR
        base = ["sprite-env", "sprite", "exec", sprite, "--cwd", reader_dir, "--", "/bin/sh", f"{reader_dir}/run.sh"]
        exec_cmd = exec_cmd or base
        finger_cmd = finger_cmd or base + ["--fingerprint"]
        if checkpoint:
            restore_cmd = restore_cmd or ["sprite-env", "sprite", "restore", sprite, checkpoint]
    if exec_cmd and not finger_cmd:
        finger_cmd = exec_cmd + ["--fingerprint"]
    return exec_cmd, restore_cmd, finger_cmd


def _failure(request, reason):
    return {"result": {"version": "1.0", "job": request["job"], "original_sha256": request["original_sha256"],
                       "reason": reason}, "diagnostics": {"ocr_invocations": 0}}


class SpriteReader:
    """Exec the reader in its Sprite, then always restore its checkpoint and verify the fingerprint."""

    mode = "live"

    def __init__(self, exec_cmd=None, restore_cmd=None, fingerprint_cmd=None, expected_fingerprint=None,
                 timeout=180, runner=None, env=None, retries=5, retry_delay=2.0):
        env = os.environ if env is None else env
        found = commands_from_env(env)
        self.exec_cmd = list(exec_cmd) if exec_cmd is not None else found[0]
        self.restore_cmd = list(restore_cmd) if restore_cmd is not None else found[1]
        self.fingerprint_cmd = list(fingerprint_cmd) if fingerprint_cmd is not None else (
            found[2] or (self.exec_cmd + ["--fingerprint"] if self.exec_cmd else []))
        self.expected = expected_fingerprint or (env.get("CANCELBY_READER_FINGERPRINT") or "").strip()
        self.timeout, self.retries, self.retry_delay = timeout, retries, retry_delay
        self.runner = runner or subprocess.run
        self.resets = 0

    def configured(self):
        """True only when exec, restore, fingerprint command and the pinned fingerprint are all set."""
        return bool(self.exec_cmd and self.restore_cmd and self.fingerprint_cmd and self.expected)

    def _fingerprint(self):
        proc = self.runner(self.fingerprint_cmd, capture_output=True, timeout=self.timeout, check=False)
        if proc.returncode != 0:
            return None
        lines = proc.stdout.decode("utf-8", "replace").strip().splitlines()
        try:
            return json.loads(lines[-1]).get("fingerprint") if lines else None
        except (ValueError, AttributeError):
            return None

    def restore(self):
        """Restore the clean checkpoint; True only if it succeeded and the fingerprint matches the pin."""
        try:
            done = self.runner(self.restore_cmd, capture_output=True, timeout=self.timeout, check=False)
            if done.returncode != 0:
                return False
            for attempt in range(self.retries):
                if self._fingerprint() == self.expected:
                    self.resets += 1
                    return True
                if attempt + 1 < self.retries:
                    time.sleep(self.retry_delay)  # the Sprite restarts after a restore
        except (OSError, subprocess.SubprocessError):
            return False
        return False

    def _exec(self, request, payload):
        try:
            proc = self.runner(self.exec_cmd, input=payload, capture_output=True, timeout=self.timeout,
                               check=False)
        except subprocess.TimeoutExpired:
            return _failure(request, "timeout")
        if proc.returncode != 0:
            raise OSError(f"reader exec exited with status {proc.returncode}")
        return json.loads(proc.stdout.decode("utf-8"))

    def read(self, request, content, ocr_enabled):
        """Return (envelope, reset_ok); the restore runs even when the read fails."""
        from .reader_client import check_reply  # noqa: PLC0415 - avoid an import cycle
        if not self.configured():
            raise NotConnectedError("Reader Sprite is not connected")
        payload = json.dumps({"input": request, "content_base64": base64.b64encode(content).decode("ascii"),
                              "ocr_enabled": bool(ocr_enabled)}).encode("utf-8")
        try:
            envelope = self._exec(request, payload)
        finally:
            reset_ok = self.restore()
        return check_reply(request, envelope), reset_ok
