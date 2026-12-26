"""Symlink-safe job files: private per-job temp directories and exclusive, no-follow file creation."""

import os
import tempfile
from pathlib import Path

from .errors import ReaderFailure

NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
BINARY = getattr(os, "O_BINARY", 0)


def private_workdir():
    """A fresh 0700 temporary directory owned by this process (use as a context manager)."""
    return tempfile.TemporaryDirectory(prefix="cancelby-reader-")


def write_private(path, data):
    """Create `path` exclusively (O_EXCL|O_NOFOLLOW) and write bytes; symlinks are refused, never followed."""
    path = Path(path)
    if path.parent.is_symlink() or path.is_symlink():
        raise ReaderFailure("corrupt", "refusing to write through a symlink")
    if path.exists():
        path.unlink()  # a stale regular file from an earlier page of this same job
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | NOFOLLOW | BINARY
    try:
        fd = os.open(path, flags, 0o600)
    except OSError as exc:
        raise ReaderFailure("corrupt", "could not create a private job file") from exc
    with os.fdopen(fd, "wb") as handle:
        handle.write(bytes(data))
    return path
