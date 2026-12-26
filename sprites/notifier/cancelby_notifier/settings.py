"""Notifier settings: data paths, feature flags, owner demo address and dashboard URL from the environment."""

import os
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
TRUE_VALUES = frozenset({"1", "true", "yes", "on"})
DEFAULT_DASHBOARD_URL = "http://127.0.0.1:8000/"


def env_flag(env, name):
    """True when an environment feature flag is set to an affirmative value (default off)."""
    return str(env.get(name, "")).strip().lower() in TRUE_VALUES


def _optional(env, name):
    value = str(env.get(name, "")).strip()
    return value or None


@dataclass(frozen=True)
class NotifierSettings:
    """Runtime configuration; holds no credentials (connectors are attached to the Sprite)."""

    data_dir: Path
    contracts_dir: Path
    owner_demo_email: str | None = None
    calendar_id: str | None = None
    feature_gmail: bool = False
    feature_calendar: bool = False
    dashboard_url: str = DEFAULT_DASHBOARD_URL


def from_env(env=None):
    """Build settings from environment variables (Gmail and Calendar are off unless enabled)."""
    env = os.environ if env is None else env
    data_dir = Path(env.get("CANCELBY_DATA_DIR") or REPO_ROOT / "var" / "notifier")
    contracts_dir = Path(env.get("CANCELBY_CONTRACTS_DIR") or REPO_ROOT / "contracts")
    return NotifierSettings(
        data_dir=data_dir,
        contracts_dir=contracts_dir,
        owner_demo_email=_optional(env, "CANCELBY_OWNER_DEMO_EMAIL"),
        calendar_id=_optional(env, "CANCELBY_DEMO_CALENDAR_ID"),
        feature_gmail=env_flag(env, "FEATURE_GMAIL"),
        feature_calendar=env_flag(env, "FEATURE_CALENDAR"),
        dashboard_url=_optional(env, "CANCELBY_DASHBOARD_URL") or DEFAULT_DASHBOARD_URL,
    )
