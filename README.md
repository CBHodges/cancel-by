# Cancel-By

**An autonomous personal agent on Fly.io Sprites that reads your subscription contracts and tells you the
last day you can cancel, and it only acts on dates it can prove with an exact quote from the document.**

### ▶ [Judge Demo — no login](https://cancelby-core-camak.sprites.app/demo)

Click a scenario and watch the agent work through its live timeline. You'll see the green/gray Table of Contents,
each proven deadline with its verified proof quotes, and an honest "Couldn't find it" for anything
it can't prove.

![Overview](docs/screenshots/01-overview.png)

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

## Proof, not guesses

Each row in the Table of Contents shows its **exact verified quotes** (rendered as text only, never as
HTML). Rows without proof don't get an invented quote. They keep their honest state:
- missing notice period → *assumption* label (or "Couldn't find it" when fallbacks are off), no quote
- conflicting documents → "Documents disagree — no deadline selected"
- unreadable scan → "Couldn't read this document"
- OCR text → "Scanned terms need your confirmation against the page image"

A row turns **green** only when you've decided (Keep / Plan to cancel) *and* the evidence is verified
*and* the deadline is established.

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
- **Core**: never parses raw files. It owns verified records and decisions, and it serves the
  owner dashboard plus the public demo.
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
| Email / calendar | preview only, nothing is sent | feature-flagged (see below) |
| Isolation | per-run in-memory DB + scratch sandbox, can't reach owner data | single-user login, CSRF |

Every timeline step is labelled `live`, `simulated`, `local`, `deterministic` or `skipped`, so the demo
never pretends to be live.

**Feature flags** (`FEATURE_OCR`, `FEATURE_GMAIL`, `FEATURE_CALENDAR`, all default off) keep secondary
features from blocking core gates. **In the current live deployment Gmail and Calendar are OFF**: no
Google Workspace connector is attached, so no email or calendar event is sent; reminder runs are
recorded in the Box log.

## Quality evidence

| Check | Result |
|---|---|
| Test suite (`pytest`) | **823 passed, 0 failed, 0 errors** |
| Governance (`scripts/check_governance.py`) | **PASS: 0 violations** (schema 0, freeze 0, short-code 0, secret 0, layout 0) across 224 governed files |
| Secret scan (governance) | **0 hits** |
| Short-code limits | every function ≤ 45 lines, every code file ≤ 350 lines, one job per file |

**Independent SAGP scan (local checker):**
The latest scan, on commit `0d71bcc` after the private planning files were removed, gave Cancel-By
**A, 100/100**.
- Semgrep scanned all 178 code files with **0 findings and 0 errors**.
- Gitleaks found **0 secrets** in the current files and across all 9 commits scanned.
- The test suite has **823 passing tests**, and governance reports **0 violations**.
- Earlier scans graded the project D (60/100) and then C (72/100). Those grades reflected scanner
  timeouts and a false-positive secret flag on a private planning document, which is no longer in
  the public repository history.
- A separate OSV-Scanner run with `--all-packages` found 0 vulnerabilities across all 71 pinned
  packages. SAGP itself omits that flag and reports 0 dependency files checked.
- Local scan coverage remains 50% because some checks (such as live TLS/headers and compliance)
  are not run by the local checker.

## Repository layout
- `sprites/reader`, `sprites/core`, `sprites/notifier`: the three Sprites (each has its own README;
  deployment steps are in `sprites/core/DEPLOY.md`).
- `contracts/`: frozen wire contracts between Sprites. `fixtures/`: synthetic documents + oracles.
- `governance/`, `scripts/check_governance.py`: automated short-code, secret and ownership gate.
- `spec/`: the hash-frozen public specification (`public_spec.json` plus its JSON Schema), which is
  the single source for `contracts/` and `fixtures/`. It contains design data, not runtime code.
  Private planning material is git-ignored and blocked by the governance gate.

```
python -m pytest -q
python scripts/check_governance.py
```
