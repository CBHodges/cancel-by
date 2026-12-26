# cancelby-notifier (Builder C)

Sprites 2 automation at 8 AM America/New_York with `sleep_if_woken`, run-key recovery,
feature-flagged Gmail/Calendar and the Box reminder log. Consumes only the eligible reminder
projection in `contracts/reminders.schema.json`.

Governance boundary (enforced by `scripts/check_governance.py`): no raw-file parser, OCR or Gemini
imports. Implementation starts after Gate G1A; nothing is built here in Gate G1.
