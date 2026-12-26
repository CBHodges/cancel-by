"""Shared pytest setup for Gate G1: repository paths, script imports and repo-copy helpers."""

import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))


@pytest.fixture(scope="session")
def root():
    """Repository root."""
    return ROOT


@pytest.fixture(scope="session")
def spec():
    """Parsed public specification (read-only)."""
    return json.loads((ROOT / "spec" / "public_spec.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def policy():
    """Parsed governance policy."""
    return json.loads((ROOT / "governance" / "policy.json").read_text(encoding="utf-8"))


def copy_repo(target, parts=("spec", "contracts", "fixtures", "governance", "scripts", "sprites")):
    """Copy selected repository parts (plus root files) into target for tamper tests."""
    for name in parts:
        shutil.copytree(ROOT / name, target / name, ignore=shutil.ignore_patterns("__pycache__"))
    for name in (".gitattributes", ".gitignore", "CLAUDE.md", "requirements-dev.txt"):
        shutil.copy2(ROOT / name, target / name)
    return target


@pytest.fixture
def repo_copy(tmp_path):
    """A disposable copy of the governed repository (not a git checkout)."""
    return copy_repo(tmp_path / "repo")
