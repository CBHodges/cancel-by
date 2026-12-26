"""Shared pytest setup for Gate G1A/G2: puts the three Sprite packages and test helpers on sys.path."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
for _extra in (ROOT / "sprites" / "reader", ROOT / "sprites" / "core", ROOT / "sprites" / "notifier",
               ROOT / "scripts", Path(__file__).resolve().parent):
    if str(_extra) not in sys.path:
        sys.path.insert(0, str(_extra))


@pytest.fixture(scope="session")
def repo_root():
    """Repository root for G2 tests."""
    return ROOT
