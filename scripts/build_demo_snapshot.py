"""Single job: build the precomputed judge-demo sample snapshot from the bundled synthetic fixtures.

Runs the real `fourteen_documents` sample pipeline once and writes its rows, keyed by the deterministic input
hash, to `sprites/core/cancelby_core/web/demo_samples_snapshot.json` so `/demo` is instant after a restart.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _sprite in ("core", "reader"):
    _path = str(ROOT / "sprites" / _sprite)
    if _path not in sys.path:
        sys.path.insert(0, _path)

from cancelby_core.web import demo_samples, demo_samples_cache  # noqa: E402


def main():
    """Compute the sample rows and save them with their cache key to the bundled snapshot path."""
    fixtures_dir = ROOT / "fixtures"
    rows = demo_samples._compute(fixtures_dir)
    key = demo_samples_cache.cache_key(fixtures_dir, demo_samples.SCENARIO, demo_samples.AS_OF)
    demo_samples_cache.save(demo_samples_cache.SNAPSHOT_PATH, key, demo_samples.SCENARIO, demo_samples.AS_OF, rows)
    print(f"wrote {len(rows)} rows to {demo_samples_cache.SNAPSHOT_PATH.relative_to(ROOT).as_posix()} key={key[:12]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
