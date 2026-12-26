# cancelby-core (Builder B)

FastAPI + SQLite + Box/Gemini. Controller for Reader I/O (`contracts/input.schema.json`), owner of
verified records (`contracts/verified.schema.json`) and producer of the reminder projection
(`contracts/reminders.schema.json`). Never opens raw files.

Governance boundary (enforced by `scripts/check_governance.py`): no raw-file parser or OCR imports,
no Gmail/Calendar client. Implementation starts after Gate G1A; nothing is built here in Gate G1.
