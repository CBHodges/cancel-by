#!/bin/sh
# cancelby-notifier morning check. Automations have no working-directory flag, so this script cd's itself:
#   fly sprites automations create -o <org> -s cancelby-notifier morning-check --cron '0 8 * * *' \
#     --timezone America/New_York --exec --after sleep_if_woken -- /bin/sh /home/sprite/cancelby/sprites/notifier/run.sh
# `run.sh install` creates the venv; `run.sh manual_demo` runs once by hand. Secrets (CANCELBY_NOTIFIER_TOKEN)
# come only from the Sprite environment or the private env file below (chmod 600, outside the repo).
set -eu
APP_ROOT="${CANCELBY_APP_ROOT:-/home/sprite/cancelby}"
VENV="${CANCELBY_VENV:-$APP_ROOT/.venv-notifier}"
ENV_FILE="${CANCELBY_ENV_FILE:-$HOME/.cancelby/notifier.env}"
cd "$APP_ROOT"
if [ "${1:-}" = "install" ]; then
  python3 -m venv "$VENV" && "$VENV/bin/pip" install --quiet -r sprites/notifier/requirements.txt
  exit 0
fi
if [ -f "$ENV_FILE" ]; then set -a; . "$ENV_FILE"; set +a; fi
export CANCELBY_MODE="${CANCELBY_MODE:-live}"
export CANCELBY_DATA_DIR="${CANCELBY_DATA_DIR:-$HOME/cancelby-data/notifier}"
export CANCELBY_CONTRACTS_DIR="${CANCELBY_CONTRACTS_DIR:-$APP_ROOT/contracts}"
export CANCELBY_SYNC_BEFORE_PROJECTION="${CANCELBY_SYNC_BEFORE_PROJECTION:-1}"
export FEATURE_GMAIL="${FEATURE_GMAIL:-0}" FEATURE_CALENDAR="${FEATURE_CALENDAR:-0}"
export PYTHONPATH="$APP_ROOT/sprites/notifier"
mkdir -p "$CANCELBY_DATA_DIR" && chmod 700 "$CANCELBY_DATA_DIR"
TRIGGER="${1:-schedule}"
if [ "$TRIGGER" = "schedule" ]; then
  exec "$VENV/bin/python" -m cancelby_notifier run --trigger schedule --woken-by-schedule
fi
exec "$VENV/bin/python" -m cancelby_notifier run --trigger "$TRIGGER"
