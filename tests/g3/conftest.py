"""Gate G3 pytest setup: the three Sprite packages plus the G2 test helpers on sys.path."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for _extra in (ROOT / "sprites" / "reader", ROOT / "sprites" / "core", ROOT / "sprites" / "notifier",
               ROOT / "tests" / "g2", Path(__file__).resolve().parent):
    if str(_extra) not in sys.path:
        sys.path.insert(0, str(_extra))
