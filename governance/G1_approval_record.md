# Gate G1 approval record: contract and governance freeze

Gate G1 is covered by tests T_CONTRACT, T_GOV and T_MANIFEST. The source is the public spec,
`spec/public_spec.json`. The status of G1 stays `pending`. This record does not mark the gate passed.

## Local evidence (produced in this repository)
- Versioned schemas: `contracts/*.schema.json`, extracted unchanged from `/contracts`, with byte and
  canonical hashes in `contracts/freeze.sha256.json`.
- Expected results: `fixtures/expected/oracles.json`, copied verbatim from the fixture oracles.
- Dependency lock: `requirements-dev.txt` (exact `==` pins).
- Ownership: `governance/policy.json` (`ownership`, `contract_ownership`, Sprite import boundaries).
- Synthetic manifest: `fixtures/manifest.sha256.json` (14 counted originals plus WS01 and the
  F14 blank variant kept outside the counted set).
- Checks: `python scripts/check_governance.py` and `python -m pytest`.

## Pending external verification (not done; do not treat as complete)
| Item | Status |
| --- | --- |
| G0 infrastructure proof (separate live-account work) | pending, not claimed |
| Upload of the 14 originals to the empty demo Box folder | pending for G1: the Box connector is now attached to the live core and notifier Sprites; this G1 record is a historical snapshot |
| Box-side hash/MIME/ID comparison against the manifest | pending for G1: the Box connector is now attached to the live core and notifier Sprites; this G1 record is a historical snapshot |
| Independent reviewer (Reviewer R) read-only check of this commit | pending |
| F15 clean-scan fixture (synthetic text; OCR exactness checked at test time in `tests/g2`) | not generated in G1 |
| Runtime T_CONTRACT semantics (stale records, forged job IDs, unauthenticated callers) | schema level only; runtime enforcement lands with the Sprite implementations |
