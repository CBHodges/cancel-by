# cancelby-notifier (Builder C)

Sprites 2 automation at 08:00 America/New_York with `sleep_if_woken`, run-key recovery,
feature-flagged Gmail/Calendar and the Box reminder log. Consumes only the eligible reminder
projection in `contracts/reminders.schema.json`. Never opens raw files and never calls Gemini.

Governance boundary (enforced by `scripts/check_governance.py`): no raw-file parser, OCR or Gemini
imports.

## Behaviour
- Run key `morning-check:<logical_date>` (Eastern date; before 08:00 ET belongs to the previous day).
  Permanent `run_history`, duplicate lock (30-minute lease takeover), missed days recorded as `missed`,
  late scheduled runs recorded as `catch_up`.
- Projection gate: frozen-contract validation, stale `state_revision`, replayed job IDs and wrong
  logical day fail closed with zero deliveries.
- Gmail (`FEATURE_GMAIL`): only `CANCELBY_OWNER_DEMO_EMAIL`; deadlines due in 0-7 days or overdue;
  Keep suppressed; one message per Eastern date, item and channel (`gmail_deliveries`); ambiguous sends
  are reconciled by delivery key before any retry.
- Calendar (`FEATURE_CALENDAR`): one stable event per item (`cancelby-<item>`), reconciled by key,
  updated in place, deactivated (never deleted) on Keep; no attendees or invitations
  (`calendar_deliveries`, `calendar_events`).
- Box reminder log per run; failed writes stay pending and are retried on the next run.

## Run
```
CANCELBY_MODE=local CANCELBY_CORE_URL=http://127.0.0.1:8000 python -m cancelby_notifier run --trigger manual_demo
```
`CANCELBY_MODE=local` uses simulated adapters (outbox, calendar and Box log JSON files under
`CANCELBY_DATA_DIR`, every entry marked `simulated`). The core URL and the notifier bearer token
(`CANCELBY_NOTIFIER_TOKEN`) come from the environment only.

## Automation
`automation.json` defines `0 8 * * *` America/New_York, `exec`, `--after sleep_if_woken`; the registered
command is `/bin/sh /home/sprite/cancelby/sprites/notifier/run.sh` (it sets the working directory, venv,
PYTHONPATH and environment). Env vars and the create command: `../core/DEPLOY.md`.

## Live status
The Box reminder log uses the shared Box gateway client (multipart `/upload/files/content`). Gmail and Calendar
stay off (`FEATURE_GMAIL`/`FEATURE_CALENDAR`) until a Google Workspace connector exists. The morning-check
automation is registered on the live notifier Sprite and runs daily at 8:00 AM ET; Gmail and Calendar stay off.
