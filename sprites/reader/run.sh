#!/bin/sh
# cancelby-reader job runner, invoked by core via the keyless guest tool:
#   sprite-env sprite exec cancelby-reader -- /bin/sh /home/sprite/cancelby/sprites/reader/run.sh
# One JSON job on stdin -> one JSON envelope on stdout. `run.sh --fingerprint` prints the baseline that
# core pins as CANCELBY_READER_FINGERPRINT. Runs with a scrubbed environment (no keys, no proxies); the
# reader itself creates a private temp directory per job and never writes into the working directory.
set -eu
APP_ROOT="${CANCELBY_APP_ROOT:-/home/sprite/cancelby}"
PY="$APP_ROOT/.venv-reader/bin/python"
[ -x "$PY" ] || PY="$(command -v python3)"
cd "$APP_ROOT/sprites/reader"
exec env -i PATH=/usr/local/bin:/usr/bin:/bin HOME="${HOME:-/tmp}" LANG=C.UTF-8 PYTHONIOENCODING=utf-8 \
  PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$APP_ROOT/sprites/reader" CANCELBY_OCR_ENGINE="${CANCELBY_OCR_ENGINE:-}" \
  "$PY" -m cancelby_reader "$@"
