# Cancel-By — non-negotiable rules

## Specification
- The repository is self-contained. Its public spec is `spec/public_spec.json` (validated against `spec/public_spec.schema.json`), and both files are hash-frozen in `governance/policy.json`. It is the only source for `contracts/` (`scripts/freeze_contracts.py`) and `fixtures/` (`scripts/generate_fixtures.py`).
- Private planning material lives in `plan/` outside this public repository. `plan/` is git-ignored and governance rejects any file under it. Never add, track, or commit it, and never copy its contents into the repo.
- Never edit the frozen public spec. Never edit fixtures, oracles, or existing tests to make a check pass. Do not delete, skip, or weaken tests.
- WS01 and the F14 blank variant stay outside the counted F01–F14 set. The F15 clean-scan OCR check uses synthetic text that is generated at test time.

## Three-Sprite architecture
- `sprites/reader`: zero-internet, zero-key OCR/PDF quarantine. Restore to a clean checkpoint after every file.
- `sprites/core`: FastAPI + SQLite + Box/Gemini, exact Unicode/UTF-16 quote verifier, 12 date rules, green/gray table of contents, single-user auth, and a public no-login judge demo.
- `sprites/notifier`: Sprites 2 automation at 8 AM ET with `sleep_if_woken`, run-key recovery, Gmail/Calendar, and Box log.

## Automated short-code governance
- Every function must be <= 50 lines (aim for <= 40).
- Every code file must be <= 350 lines (aim for <= 300).
- One focused job per file.
- Zero secrets in code or logs. Never print or commit credentials.

## Locked safeguards
Keep all four safeguards ON:
1. OCR-extracted terms require human confirmation.
2. Documents are limited to 10 MiB.
3. A Keep decision suppresses reminders.
4. Duplicate deliveries are prevented, and a blank-scan unreadable test must exist.

## Walking Skeleton and feature flags
- The Walking Skeleton runs BOTH:
  - `F05`: as_of 2027-01-09, expected cancel-by 2027-01-16.
  - `WS01`: expected cancel-by 2027-05-31.
- Gmail, Calendar, and OCR are feature-flagged so they never block core gates.

## Gates
- Every gate must pass with 0 test failures, 0 errors, 0 secret-scan hits, and 0 governance violations.
- Stop after the assigned gate. Do not push, deploy, publish, or submit without explicit approval.
- Never touch, inspect, or kill existing Claude Desktop or Claude Code processes.
