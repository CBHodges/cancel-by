# cancelby-core (Builder B)

FastAPI + SQLite + Box/Gemini. Controller for Reader I/O (`contracts/input.schema.json`), owner of
verified records (`contracts/verified.schema.json`) and producer of the reminder projection
(`contracts/reminders.schema.json`). Never opens raw files: every document goes through the Reader
quarantine, which is restored to a clean checkpoint after each file.

Governance boundary (enforced by `scripts/check_governance.py`): no raw-file parser or OCR imports,
no Gmail/Calendar client.

## Layout
- `engine/`: the 12 date rules (R3 12.1–12.12) on three independent axes (evidence / deadline / decision).
- `evidence/`: exact quote verifier (Unicode code points ↔ UTF-16 offsets), clause semantics, injection quarantine.
- `extraction/`: deterministic offline extractor (`simulated`) and a keyless Gemini connector via the Sprites connector URL.
- `analysis/`: item results, green/gray Table of Contents, reminder projection.
- `storage/`: SQLite (WAL) with optimistic-concurrency decisions and append-only history.
- `connectors/`: local Box folder (simulated) / Sprites Box connector; local quarantine Reader / Sprite Reader.
- `pipeline/`: agent and the live Agent Timeline (each step labelled live / simulated / local / deterministic / skipped).
- `web/`: owner dashboard (single-user login, CSRF), notifier API (bearer token), public no-login judge demo.

## Run locally
```
.venv/Scripts/python -m cancelby_core hash-password      # prompts; set the result as CANCELBY_OWNER_PASSWORD_HASH
PYTHONPATH=sprites/core:sprites/reader .venv/Scripts/python -m cancelby_core serve
```
Open `/demo` for the judge demo (no login) or `/` for the owner dashboard.

Environment: see `DEPLOY.md` (single source for every live variable, operator grant and start command).
`python -m cancelby_core check-config` validates live settings and runs the Walking Skeleton self-check.

## Live status
Box (v2 API) and Gemini (generateContent) go through auto-discovered Sprites gateways; request shapes match
the G3 live probe. The reader runs via keyless `sprite-env sprite exec/restore` with a pinned post-restore
fingerprint. Not yet deployed: operator grants, the reader checkpoint and the service registration are
pending (see `DEPLOY.md`).
