"""Enumerate repository files for governance checks and load the governance policy."""

import json
import os
import subprocess
from pathlib import Path

POLICY_PATH = "governance/policy.json"
DEFAULT_SKIP_DIRS = (".git", ".venv", "venv", "__pycache__", ".pytest_cache", "node_modules")


def load_policy(root):
    """Return the parsed governance policy for a repository root."""
    return json.loads((Path(root) / POLICY_PATH).read_text(encoding="utf-8"))


def _git_files(root):
    """Tracked plus untracked-but-not-ignored files, or None when git is unavailable."""
    if not (Path(root) / ".git").exists():
        return None
    try:
        result = subprocess.run(
            ["git", "-c", "core.quotepath=off", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            cwd=root, capture_output=True, check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    names = [n for n in result.stdout.decode("utf-8").split("\0") if n]
    return sorted({n for n in names if (Path(root) / n).is_file()})


def walk_files(root, skip_dirs=DEFAULT_SKIP_DIRS):
    """Every file under root (POSIX relative paths), skipping tool/cache directories."""
    found = []
    for current, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in skip_dirs)
        for name in files:
            found.append(Path(current, name).relative_to(root).as_posix())
    return sorted(found)


def repo_files(root, skip_dirs=DEFAULT_SKIP_DIRS):
    """Files governed in this repository: git's view when available, else a filesystem walk."""
    files = _git_files(root)
    return files if files is not None else walk_files(root, skip_dirs)
