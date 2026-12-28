"""Core settings from the environment: data paths, mode, feature flags, opt-ins and auth material.

Only hashes of credentials are read (owner password hash, notifier token hash); raw secrets are
never stored in code, settings files or logs.
"""

import os
from dataclasses import dataclass, field
from pathlib import Path

from .web.client_ip import parse_trusted

REPO_ROOT = Path(__file__).resolve().parents[3]
MAX_DOCUMENT_BYTES = 10 * 1024 * 1024


def _flag(env, name, default=False):
    value = env.get(name)
    return default if value is None else value.strip().lower() in ("1", "true", "yes", "on")


@dataclass
class CoreSettings:
    """Runtime configuration for cancelby-core."""

    data_dir: Path
    mode: str = "local"
    feature_ocr: bool = False
    feature_gmail: bool = False
    feature_calendar: bool = False
    opt_in_fallbacks: bool = False
    as_of: str | None = None
    owner_password_hash: str | None = None
    notifier_token_sha256: str | None = None
    secure_cookies: bool = True
    session_ttl_seconds: int = 8 * 3600
    box_inbox: Path | None = None
    fixtures_dir: Path = field(default=REPO_ROOT / "fixtures")
    trusted_proxies: tuple = ()
    public_url: str | None = None
    feature_pinecone: bool = True
    pinecone_index: str = "cancelby-contracts"
    pinecone_namespace: str = "contracts"
    feature_deepgram: bool = True
    deepgram_tts_model: str = "aura-2-thalia-en"
    workos_client_id: str | None = None
    workos_api_key: str | None = field(default=None, repr=False)
    workos_redirect_uri: str | None = None
    workos_allowed_emails: tuple[str, ...] = ()
    feature_workos: bool = False
    owner_names: tuple[str, ...] = ()

    @property
    def db_path(self):
        """SQLite file for the owner workspace."""
        return Path(self.data_dir) / "core.sqlite3"

    @property
    def flags(self):
        """Feature flag view for the dashboard (Secondary features never block core gates)."""
        return {"ocr": self.feature_ocr, "gmail": self.feature_gmail, "calendar": self.feature_calendar,
                "pinecone": self.feature_pinecone, "deepgram": self.feature_deepgram, "workos": self.feature_workos}


def _text(env, *names, default=None):
    for name in names:
        value = (env.get(name) or "").strip()
        if value:
            return value
    return default


def partner_settings(env):
    """Pinecone, Deepgram and WorkOS options (the WorkOS API key is held in memory, never logged)."""
    client_id, api_key = _text(env, "WORKOS_CLIENT_ID"), _text(env, "WORKOS_API_KEY")
    emails = tuple(e.strip().lower() for e in (env.get("WORKOS_ALLOWED_EMAILS") or "").split(",") if e.strip())
    return {
        "feature_pinecone": _flag(env, "FEATURE_PINECONE", True),
        "pinecone_index": _text(env, "CANCELBY_PINECONE_INDEX", "PINECONE_INDEX", default="cancelby-contracts"),
        "pinecone_namespace": _text(env, "CANCELBY_PINECONE_NAMESPACE", default="contracts"),
        "feature_deepgram": _flag(env, "FEATURE_DEEPGRAM", True),
        "deepgram_tts_model": _text(env, "CANCELBY_DEEPGRAM_TTS_MODEL", default="aura-2-thalia-en"),
        "workos_client_id": client_id, "workos_api_key": api_key,
        "workos_redirect_uri": _text(env, "WORKOS_REDIRECT_URI"), "workos_allowed_emails": emails,
        "feature_workos": _flag(env, "FEATURE_WORKOS", bool(client_id and api_key)),
    }


def from_env(env=None):
    """Build settings from environment variables (all optional; safe local defaults)."""
    env = os.environ if env is None else env
    inbox = env.get("CANCELBY_BOX_INBOX")
    return CoreSettings(
        data_dir=Path(env.get("CANCELBY_DATA_DIR", REPO_ROOT / "var" / "core")),
        mode=env.get("CANCELBY_MODE", "local"),
        feature_ocr=_flag(env, "FEATURE_OCR"), feature_gmail=_flag(env, "FEATURE_GMAIL"),
        feature_calendar=_flag(env, "FEATURE_CALENDAR"),
        opt_in_fallbacks=_flag(env, "CANCELBY_OPT_IN_FALLBACKS"),
        as_of=env.get("CANCELBY_AS_OF") or None,
        owner_password_hash=env.get("CANCELBY_OWNER_PASSWORD_HASH") or None,
        notifier_token_sha256=env.get("CANCELBY_NOTIFIER_TOKEN_SHA256") or None,
        secure_cookies=_flag(env, "CANCELBY_SECURE_COOKIES", True),
        box_inbox=Path(inbox) if inbox else None,
        fixtures_dir=Path(env.get("CANCELBY_FIXTURES_DIR") or REPO_ROOT / "fixtures"),
        trusted_proxies=parse_trusted(env.get("CANCELBY_TRUSTED_PROXIES", "")),
        public_url=(env.get("CANCELBY_PUBLIC_URL") or "").strip() or None,
        owner_names=tuple(n.strip() for n in (env.get("CANCELBY_OWNER_NAME") or "").split(",") if n.strip()),
        **partner_settings(env),
    )
