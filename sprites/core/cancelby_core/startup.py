"""Startup checks: refuse live mode with missing configuration, and prove the judge demo works standalone.

Only variable NAMES are ever reported, never values.
"""

import os
import tempfile
from pathlib import Path

from .connectors import gateway
from .connectors.sprite_reader import SpriteReader
from .settings import partner_settings

EXPECTED_DATES = ("2027-01-16", "2027-05-31")  # F05 as_of 2027-01-09, and WS01
REQUIRED_LIVE = ("CANCELBY_DATA_DIR", "CANCELBY_OWNER_PASSWORD_HASH", "CANCELBY_NOTIFIER_TOKEN_SHA256",
                 "CANCELBY_BOX_FOLDER_ID")


def live_config_problems(env=None, runner=None):
    """Names of missing/forbidden live settings (empty list = ready). Local mode has no requirements."""
    env = os.environ if env is None else env
    if env.get("CANCELBY_MODE", "local") != "live":
        return []
    problems = [f"{name} is not set" for name in REQUIRED_LIVE if not (env.get(name) or "").strip()]
    if (env.get("CANCELBY_AS_OF") or "").strip():
        problems.append("CANCELBY_AS_OF must be unset in live mode")
    for provider in ("box", "gemini"):
        if not gateway.discover(provider, env, runner):
            problems.append(f"{provider} gateway not found (attach the connector or set "
                            f"CANCELBY_{provider.upper()}_GATEWAY_URL)")
    partner = partner_settings(env)
    if partner["feature_workos"] and not partner["workos_allowed_emails"]:
        problems.append("WORKOS_ALLOWED_EMAILS is not set while WorkOS sign-in is enabled (refusing fail-open)")
    if not SpriteReader(env=env).configured():
        problems.append("reader not configured (CANCELBY_READER_SPRITE + CANCELBY_READER_CHECKPOINT, or "
                        "CANCELBY_READER_EXEC/RESTORE, plus CANCELBY_READER_FINGERPRINT)")
    return problems


def demo_selfcheck(fixtures_dir, timeout=120):
    """Run the Walking Skeleton demo once (F05 + WS01); returns (ok, detail)."""
    from .web.demo import DemoRuns  # noqa: PLC0415 - keeps `check-config` light
    with tempfile.TemporaryDirectory(prefix="cancelby-selfcheck-") as scratch:
        demo = DemoRuns(fixtures_dir, Path(scratch), max_active=1)
        run_id = demo.start("walking_skeleton")
        if not demo.wait(run_id, timeout):
            return False, "walking skeleton timed out"
        view = demo.view(run_id)
        if view["error"]:
            return False, f"walking skeleton failed: {view['error']}"
        dates = {row["date"] for row in view["items"]}
        missing = [d for d in EXPECTED_DATES if d not in dates]
        return (not missing), ("walking skeleton ok" if not missing else f"missing dates {missing}")
