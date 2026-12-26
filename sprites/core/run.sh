#!/bin/sh
# cancelby-core Sprite service. Register as the Sprite's "http" service (port 8080):
#   fly sprites services register -o <org> -s cancelby-core http --port 8080 \
#     --cwd /home/sprite/cancelby -- /bin/sh /home/sprite/cancelby/sprites/core/run.sh
# `run.sh install` creates the venv once (core has outbound internet). No secrets live in this file:
# they come from the service environment or the private env file below (chmod 600, outside the repo).
set -eu
APP_ROOT="${CANCELBY_APP_ROOT:-/home/sprite/cancelby}"
VENV="${CANCELBY_VENV:-$APP_ROOT/.venv-core}"
ENV_FILE="${CANCELBY_ENV_FILE:-$HOME/.cancelby/core.env}"
cd "$APP_ROOT"
if [ "${1:-}" = "install" ]; then
  python3 -m venv "$VENV"
  "$VENV/bin/pip" install --quiet -r sprites/core/requirements.txt
  exit 0
fi
if [ -f "$ENV_FILE" ]; then set -a; . "$ENV_FILE"; set +a; fi
export CANCELBY_MODE="${CANCELBY_MODE:-live}"
export CANCELBY_DATA_DIR="${CANCELBY_DATA_DIR:-$HOME/cancelby-data/core}"
export CANCELBY_READER_DIR="${CANCELBY_READER_DIR:-$APP_ROOT/sprites/reader}"
export PYTHONPATH="$APP_ROOT/sprites/core:$APP_ROOT/sprites/reader"
export PYTHONDONTWRITEBYTECODE=1
unset CANCELBY_AS_OF
mkdir -p "$CANCELBY_DATA_DIR" && chmod 700 "$CANCELBY_DATA_DIR"
"$VENV/bin/python" -m cancelby_core check-config
exec "$VENV/bin/python" -m cancelby_core serve --host 0.0.0.0 --port "${CANCELBY_PORT:-8080}"
