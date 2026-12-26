# cancelby-reader (Builder A)

Zero-internet, zero-key OCR/PDF quarantine. Opens raw PDF, .eml and scans; returns text, spans and
both SHA-256 hashes using the frozen `contracts/reader.schema.json` or `contracts/failure.schema.json`.
Restores its clean checkpoint after every file.

Governance boundary (enforced by `scripts/check_governance.py`): no network, connector, key or
database imports. Implementation starts after Gate G1A; nothing is built here in Gate G1.
