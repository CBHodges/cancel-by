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

Environment (all optional): `CANCELBY_DATA_DIR`, `CANCELBY_MODE`, `CANCELBY_AS_OF`, `CANCELBY_BOX_INBOX`,
`CANCELBY_OPT_IN_FALLBACKS`, `CANCELBY_OWNER_PASSWORD_HASH`, `CANCELBY_NOTIFIER_TOKEN_SHA256`,
`CANCELBY_SECURE_COOKIES`, `FEATURE_OCR`, `FEATURE_GMAIL`, `FEATURE_CALENDAR`; live connectors:
`CANCELBY_BOX_CONNECTOR_URL`, `CANCELBY_BOX_FOLDER_ID`, `CANCELBY_GEMINI_CONNECTOR_URL`, `CANCELBY_GEMINI_MODEL`,
`CANCELBY_READER_EXEC`, `CANCELBY_READER_RESTORE`. No keys are stored in code; live credentials live only in Sprites connectors.

## Live status
Live Box, Gemini and Sprites connectors are implemented but **not connected or verified** (Gate G2 is local only).
