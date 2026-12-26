"""Checkpoint helpers: package fingerprint for baseline verification and job workspace reset."""

import hashlib
import shutil
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent


def package_fingerprint(package_dir=PACKAGE_DIR):
    """SHA-256 over the sorted package .py files (relative name and bytes)."""
    digest = hashlib.sha256()
    for path in sorted(Path(package_dir).glob("*.py")):
        digest.update(path.name.encode("utf-8") + b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def workspace_is_clean(path):
    """True when the job workspace is absent or an empty directory."""
    path = Path(path)
    if not path.exists():
        return True
    return path.is_dir() and not any(path.iterdir())


def reset_workspace(path):
    """Delete everything inside a job workspace and confirm it is clean."""
    path = Path(path)
    if path.is_dir():
        for child in path.iterdir():
            if child.is_dir() and not child.is_symlink():
                shutil.rmtree(child)
            else:
                child.unlink()
    return workspace_is_clean(path)
