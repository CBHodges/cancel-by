"""Bridge core reader jobs to Sprites 2 exec, which wraps output and does not forward stdin."""

import base64
import json
import subprocess
import sys
import time

READER = "cancelby-reader"
RUN = "/home/sprite/cancelby/sprites/reader/run.sh"
CHUNK = 64000
ARG_SIZE = 4000
DEADLINE = [0.0]


def decode(proc):
    """Extract the remote command result and reject errors or truncated output."""
    if proc.returncode != 0:
        raise RuntimeError(f"sprite exec failed with status {proc.returncode}")
    final = None
    for line in proc.stdout.decode("utf-8").splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        if event.get("type") == "error" or "error" in event:
            raise RuntimeError("sprite exec reported a remote error")
        if "exit_status" in event:
            final = event
    if final is None:
        raise RuntimeError("sprite exec returned no final result")
    if final.get("truncated"):
        raise RuntimeError("sprite exec output was truncated")
    if final.get("exit_status") != 0:
        raise RuntimeError(f"reader command exited with status {final.get('exit_status')}")
    return final.get("stdout") or ""


def call(args):
    """Run one command on the isolated reader and return its plain stdout."""
    remaining = DEADLINE[0] - time.monotonic()
    if remaining <= 1:
        raise RuntimeError("reader bridge timed out")
    timeout_ms = int(min(remaining - 0.5, 120) * 1000)
    cmd = ["sprite-env", "sprite", "exec", READER, "--no-stream",
           "--timeout-ms", str(timeout_ms), "--max-output-bytes", "10485760", "--", *args]
    proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, timeout=remaining)
    return decode(proc)


def shell(script, *args):
    """Run a fixed shell script on the reader with data passed as separate arguments."""
    return call(["/bin/sh", "-c", script, "cancelby-bridge", *args])


def pieces(encoded):
    """Split encoded data into arguments below the platform's per-argument limit."""
    return [encoded[i:i + ARG_SIZE] for i in range(0, len(encoded), ARG_SIZE)]


def chunked(encoded):
    """Transfer a large job in batches; the controller restores the reader after every job."""
    folder = shell("umask 077; mktemp -d /tmp/cancelby-transfer.XXXXXX").strip()
    # The remote reader creates a unique, private directory with mktemp -d.
    if not folder.startswith("/tmp/cancelby-transfer.") or "/" in folder[len("/tmp/"):]:  # nosec B108
        raise RuntimeError("reader returned an invalid transfer directory")
    try:
        for start in range(0, len(encoded), CHUNK):
            shell('set -eu; umask 077; folder="$1"; shift; printf %s "$@" >> "$folder/job"',
                  folder, *pieces(encoded[start:start + CHUNK]))
        return shell('set -eu; base64 -d "$1/job" | /bin/sh "$2"', folder, RUN)
    finally:
        try:
            shell('rm -rf -- "$1"', folder)
        except Exception:
            pass


def main():
    """Run a reader job from stdin, or request the reader fingerprint."""
    DEADLINE[0] = time.monotonic() + 170
    try:
        if sys.argv[1:] == ["--fingerprint"]:
            output = call(["/bin/sh", RUN, "--fingerprint"])
        elif not sys.argv[1:]:
            encoded = base64.b64encode(sys.stdin.buffer.read()).decode("ascii")
            if len(encoded) <= CHUNK:
                output = shell('set -eu; runner="$1"; shift; printf %s "$@" | base64 -d | /bin/sh "$runner"',
                               RUN, *pieces(encoded))
            else:
                output = chunked(encoded)
        else:
            raise RuntimeError("unsupported bridge arguments")
        json.loads(output)
        sys.stdout.write(output)
        return 0
    except Exception as exc:
        # Do not print exception details that could include document arguments.
        sys.stderr.write(f"reader bridge failed: {type(exc).__name__}\n")
        return 1


if __name__ == "__main__":
    sys.exit(main())
