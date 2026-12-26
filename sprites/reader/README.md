# cancelby-reader (Builder A)

Zero-internet, zero-key OCR/PDF quarantine. Opens raw PDF, .eml, plain text and scans; returns text,
code-point spans and both SHA-256 hashes using the frozen `contracts/reader.schema.json` or
`contracts/failure.schema.json`. The controller (core) restores the clean checkpoint after every file.

Governance boundary (enforced by `scripts/check_governance.py`): no network, connector, key or
database imports. At runtime the CLI also installs an audit-hook network guard.

## Interface
- Library: `cancelby_reader.service.read_document(request, content, *, ocr_enabled, workdir)` returns
  `{"result": <reader|failure contract>, "diagnostics": {ocr_invocations, active_content_flags, engine,
  pages, confidence}}`.
- CLI (one job per process; job files go to a private `tempfile.TemporaryDirectory()`, created with
  O_EXCL/O_NOFOLLOW and symlink refusal, never into the cwd). On the Sprite: `sh run.sh` (scrubbed env),
  invoked by core via `sprite-env sprite exec`; see `../core/DEPLOY.md`:
  `python -m cancelby_reader < request.json` where the request is
  `{"input": <input contract>, "content_base64": "...", "ocr_enabled": false}`.
- Checkpoint baseline: `python -m cancelby_reader --fingerprint`;
  `cancelby_reader.checkpoint.workspace_is_clean(path)` / `reset_workspace(path)`.

## Behaviour
- Size and digest are checked before parsing (10 MiB cap, 1,000,000 character cap).
- Text is never normalized. Pages/parts are joined with `"\n\f\n"`; spans are zero-based,
  end-exclusive Unicode code points (one per page/part; one per line with a pixel box for OCR).
- PDF active content (`/JavaScript`, `/OpenAction`, `/Launch`, embedded files, ...) is detected
  statically, including hex-escaped names and Flate streams, and fails with `active_content`.
- OCR is feature-flagged by the request (`ocr_enabled`). Default engine: the deterministic offline
  `cancelby-glyph-ocr 1.0` (5x7 raster font, exact matches only). Set `CANCELBY_OCR_ENGINE=tesseract`
  to use an installed offline tesseract instead.
- Failure reasons: `blank` (no text, no inked image), `unsupported` (image-only pages or raw images
  with OCR disabled / no engine, unknown media), `corrupt` (bad metadata, digest/length mismatch,
  undecodable input), `low_confidence` (unrecognized glyphs), `timeout`, `resource_limit`,
  `active_content`.
