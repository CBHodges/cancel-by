# Cancel-By

**Cancel-By reads your contracts and tells you the last day you can cancel, and it shows the exact sentence that proves it.**

- ▶ **Judge demo (no login):** https://cancelby-core-camak.sprites.app/demo
- 🎬 **Video (2 minutes):** https://youtu.be/zF-F_UcqlMU
- **Post on X:** https://x.com/CraigHodge64721/status/2137598222428184871

Click a scenario and watch the agent work through its live timeline. You'll see the green/gray Table of Contents,
each proven deadline with its verified proof quotes, and an honest "Couldn't find it" for anything
it can't prove.

![Overview](docs/screenshots/01-overview.png)

## Why this needs Sprites

Contracts are untrusted files. Cancel-By splits the work across three Sprites so the part that opens files
never holds a key or touches the internet.

| Sprite | What it isolates | Connectors it uses |
|---|---|---|
| `cancelby-reader` | Opens untrusted files. No internet, no keys, no web server. Restored to a clean checkpoint after every file. | None |
| `cancelby-core` | Checks every quote, works out the dates, keeps the records, serves the owner dashboard and the public demo. Keys stay in the connectors, never in the Sprite. | Box, Gemini, Pinecone, Deepgram |
| `cancelby-notifier` | Wakes at 8:00 AM ET for the morning check, writes the reminder log to Box, then sleeps. Never opens documents. | Box |

These connector facts were checked on the live Sprites. The full diagram is in
[3-Sprite security architecture](#3-sprite-security-architecture) below.

## Built with Graph-First Development

Cancel-By was built with Craig Hodges's Graph-First method. The business terms and rules are defined first,
in plain words. Then the AI writes small, tested programs from them, and automated checks keep every program
short and focused. You can read the public white paper here: https://zenodo.org/records/24725886

## What the agent does, unattended

Every morning at **8:00 AM America/New_York** a Sprites automation wakes the notifier and the agent:

1. **Box watch**: finds new contracts, renewal emails and scans in your Box folder.
2. **Quarantine read**: extracts text inside a zero-internet, zero-key Reader Sprite.
3. **Checkpoint wipe**: restores the Reader to a clean checkpoint after *every* file.
4. **Gemini extraction**: proposes terms. These are only proposals until they're verified.
5. **Quote proof**: accepts a term only if its quote matches the extracted text **exactly**
   (Unicode code points and UTF-16 offsets). Prompt-injection text is quarantined.
6. **Date math**: 12 deterministic date rules (notice periods, weekdays, month ends, leap years, time zones).
7. **Alert**: reminder projection for the notifier. Duplicate deliveries are prevented by run-key recovery.
8. **Box audit log**: writes a verified deadline export and reminder log back to Box.

![Agent Timeline](docs/screenshots/02-agent-timeline.png)

## Your real calendar and inbox

- **Calendar subscription:** the owner dashboard shows a private *Calendar Subscription URL*
  (`/calendar/<token>.ics`). Paste it once into Google Calendar (**Other calendars → + → From URL**). Every
  verified cancel-by deadline then appears as an all-day event with reminders 3 days and 1 day before.
  The event includes the exact proof quote and the renewal date. Items marked Keep, unresolved items and
  scans awaiting your confirmation are left out. The token is random, persisted in SQLite and checked in
  constant time. It's redacted from logs, never shown on public pages, and **Reset link** replaces it.
- **Per item:** each verified card has **Add to Google Calendar** (one click) and **Download .ics**.
- **Email:** upload a saved `.eml` on the dashboard, or click **Sync Inbox** to poll the AgentMail
  connector (read-only, GET requests only). Each PDF/PNG/JPEG/TXT attachment and the email body go through
  the same quarantine read, checkpoint wipe, extraction, quote proof and date math. A body that's only a
  cover note ("see attached") is not read as a separate item. If the AgentMail connector isn't attached,
  **Sync Inbox** reports `not_connected`.

## Proof, not guesses

Each row in the Table of Contents shows its **exact verified quotes** (rendered as text only, never as
HTML). Rows without proof don't get an invented quote. They keep their honest state:
- missing notice period → *assumption* label (or "Couldn't find it" when fallbacks are off), no quote
- conflicting documents → "Documents disagree — no deadline selected"
- unreadable scan → "Couldn't read this document"
- OCR text → "Scanned terms need your confirmation against the page image"

A row turns **green** only when you've decided (Keep / Plan to cancel) *and* the evidence is verified
*and* the deadline is established.

Signed in, you can **Delete** a contract that doesn't belong (from its row or its detail page, after a
confirmation). It disappears from the list, totals, reminders and exports, and Box or inbox syncs won't bring
it back; uploading the same file yourself restores it fresh. The public demo has no Delete button.

Every contract is tagged **Money Out** (you pay: vendor subscriptions), **Money In** (you are paid: customer or
client contracts) or **No Cost / Neutral** (e.g. an NDA). The tag is auto-detected offline from the document's
role wording, matched against the optional `CANCELBY_OWNER_NAME` setting (comma-separated aliases), and you can
flip it with one click; the dashboard keeps Annual Spend (Money Out) and Annual Revenue (Money In) as separate
totals that are never mixed, and a filter shows All, Money Out or Money In.

![Proof and gap](docs/screenshots/03-proof-and-gap.png)

## 3-Sprite security architecture

```mermaid
flowchart LR
  Box[(Box folder)] -->|connector, no keys in code| Core
  subgraph Core["cancelby-core Sprite"]
    API["FastAPI + SQLite<br/>quote verifier · 12 date rules<br/>owner login · public /demo"]
  end
  Core -->|"sprite exec (JSON job)<br/>then restore checkpoint"| Reader
  subgraph Reader["cancelby-reader Sprite"]
    R["PDF/OCR/email text extraction<br/>deny-all egress · no keys · no HTTP server"]
  end
  Core -->|Gemini connector| Gemini[(Gemini)]
  Notifier["cancelby-notifier Sprite<br/>8 AM ET automation · sleep_if_woken<br/>run-key recovery"] -->|bearer token| Core
  Notifier -->|reminder log| Box
  Notifier -.->|"Gmail / Calendar (feature-flagged, OFF)"| Google[(Google)]
```

- **Reader**: untrusted bytes are only ever opened here. It has no network, no credentials and no
  socket/HTTP imports (governance-enforced), and it's restored to a pinned clean checkpoint after every file.
- **Core**: never parses document contents. For emails it only splits the MIME structure (stdlib `email`)
  and sends every attachment and the body to the Reader. It owns verified records and decisions, and it
  serves the owner dashboard, the calendar feed and the public demo.
- **Notifier**: receives only eligible reminder data and has no document parsers.

### Locked safeguards (all ON)
1. OCR-extracted terms require human confirmation. 2. Documents are capped at 10 MiB.
3. A Keep decision suppresses reminders. 4. Duplicate deliveries are prevented, and a blank-scan test
checks the "unreadable" path.

## Public demo vs. live mode

| | Public `/demo` (no login) | Live owner mode |
|---|---|---|
| Documents | 14 synthetic fixtures + Walking Skeleton (F05 → 2027-01-16, WS01 → 2027-05-31) | Owner's Box folder |
| Clock | simulated `as_of` per scenario | real clock |
| Reader | real quarantine reader process, labelled `local` | Reader Sprite with checkpoint restore |
| Extraction | deterministic offline extractor, labelled `simulated` | Gemini via Sprites connector |
| Email / calendar | preview only, nothing is sent | `.ics` subscription feed + `.eml`/AgentMail intake; Gmail/Calendar push feature-flagged (see below) |
| Isolation | per-run in-memory DB + scratch sandbox, can't reach owner data | single-user login, CSRF |

Every timeline step is labelled `live`, `simulated`, `local`, `deterministic` or `skipped`, so the demo
never pretends to be live.

**Feature flags** (`FEATURE_OCR`, `FEATURE_GMAIL`, `FEATURE_CALENDAR`, all default off) keep secondary
features from blocking core gates. **In the current live deployment Gmail and Calendar are OFF**: no
Google Workspace connector is attached, so the notifier sends no email and pushes no calendar event;
reminder runs are recorded in the Box log. The `.ics` subscription feed needs no connector. Google
Calendar pulls it.

## Quality evidence

| Check | Result |
|---|---|
| Test suite (`pytest`) | **1283 passed, 0 failed, 0 errors** |
| Governance (`scripts/check_governance.py`) | **PASS: 0 violations** (schema 0, freeze 0, short-code 0, secret 0, layout 0) across 246 governed files |
| Secret scan (governance) | **0 hits** |
| Short-code limits | every function ≤ 45 lines, every code file ≤ 350 lines, one job per file |

## Repository layout
- `sprites/reader`, `sprites/core`, `sprites/notifier`: the three Sprites (each has its own README;
  deployment steps are in `sprites/core/DEPLOY.md`).
- `contracts/`: frozen wire contracts between Sprites. `fixtures/`: synthetic documents + oracles.
- `governance/`, `scripts/check_governance.py`: automated short-code, secret and ownership gate.
- `spec/`: the hash-frozen public specification (`public_spec.json` plus its JSON Schema), which is
  the single source for `contracts/` and `fixtures/`. It contains design data, not runtime code.

```
python -m pytest -q
python scripts/check_governance.py
```
