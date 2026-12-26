"""Reader CLI: JSON request on stdin -> JSON envelope on stdout, with the network guard installed."""

import base64
import binascii
import hashlib
import json
import sys
from pathlib import Path

from . import netguard
from .checkpoint import package_fingerprint
from .envelope import failure_envelope
from .request import safe_job
from .safe_files import private_workdir
from .service import read_document


def _handle(raw):
    try:
        payload = json.loads(raw.decode("utf-8"))
        request = payload["input"]
        content = base64.b64decode(payload["content_base64"], validate=True)
        ocr_enabled = payload.get("ocr_enabled", False)
        if not isinstance(ocr_enabled, bool):
            raise TypeError("ocr_enabled must be a boolean")
    except (UnicodeDecodeError, ValueError, KeyError, TypeError, binascii.Error):
        job = safe_job(payload.get("input")) if isinstance(locals().get("payload"), dict) else "INVALID-JOB"
        return failure_envelope(job, hashlib.sha256(raw).hexdigest(), "corrupt")
    with private_workdir() as workdir:  # never the cwd: a private 0700 directory per job
        return read_document(request, content, ocr_enabled=ocr_enabled, workdir=Path(workdir))


def main(argv=None):
    """Run one job (or print the package fingerprint with --fingerprint)."""
    argv = sys.argv[1:] if argv is None else argv
    netguard.install()
    if argv == ["--fingerprint"]:
        sys.stdout.write(json.dumps({"fingerprint": package_fingerprint()}) + "\n")
        return 0
    envelope = _handle(sys.stdin.buffer.read())
    sys.stdout.write(json.dumps(envelope, ensure_ascii=True) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
