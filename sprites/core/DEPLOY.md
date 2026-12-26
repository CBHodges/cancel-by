# Cancel-By live deployment: the one place for env vars, grants and start commands

Nothing below is deployed automatically. Every step needs the operator's explicit approval.
No keys or tokens live in the repo. The Box and Gemini gateways hold the provider credentials.
The only raw secret on any Sprite is the notifier bearer token, stored as a Sprite secret or env file.

## Mechanisms (verified shapes: G3 live probe, Dec 26 2026)
- **Gateways:** core and the notifier run `sprite-env connectors list` at startup. This command prints JSON
  already and rejects `--json`. They take `connections[].gateway_base_url` for `provider` `box` and `gemini`,
  so connection IDs and URLs are never hardcoded. An env override wins over discovery.
- **Box:** `<box>/2.0/folders/{id}/items?fields=id,name,size,sha1,modified_at&offset=&limit=100`
  (paginated, subfolders up to depth 3, `cancel-by-exports` is skipped).
  `<box>/2.0/files/{id}/content` follows redirects and streams with a hard 10 MiB cap; the listed size is
  checked first. Uploads go to `<box>/upload/files/content`, or `<box>/upload/files/{id}/content` on a name
  conflict. They are multipart with `attributes` before `file`. Core and the notifier use one shared client:
  `connectors/box_api.py` is copied byte-for-byte into `cancelby_notifier/box_api.py`, and a test enforces this.
- **Gemini:** `<gemini>/v1beta/models/{model}:generateContent` with `systemInstruction`, a JSON
  `responseSchema` and `temperature 0`. The reply is read from `candidates[0].content.parts[*].text`,
  skipping thought parts. The default model is `gemini-2.5-flash`.
- **Reader (C1):** keyless guest tool on core:
  - `sprite-env sprite exec cancelby-reader -- /bin/sh <dir>/run.sh` sends the JSON job on stdin and gets
    the JSON envelope on stdout.
  - `sprite-env sprite restore cancelby-reader <checkpoint>` restores the checkpoint after every file.
  - `run.sh --fingerprint` must then equal `CANCELBY_READER_FINGERPRINT`, or the restore is reported
    as failed (`reset_failed`).
  - If the reader isn't configured, documents fail as "not connected". Core never parses live documents
    itself.
  - The reader has no HTTP server, because its governance boundary forbids socket/http imports.

## Operator grants and privileges (run from the operator machine, never from a Sprite)
1. Allow cancelby-core to exec on and restore cancelby-reader. These are the `sprite-env sprite exec` and
   `sprite-env sprite restore` privileges; the probe found core with `privileges: {}`. Grant only these
   two, only on cancelby-reader. Never put a Fly or Sprites token on core.
2. Keep the reader's network policy at `{"rules":[{"action":"deny","domain":"*"}]}`, with no connectors and
   no service grants. Never use `sprite_public_internet` on the reader.
3. Box connector: attach it to cancelby-core and cancelby-notifier (access policy label `box-access`).
   Gemini connector: attach it to cancelby-core only (`name_prefix: cancelby-core`).
4. Core's `http` service on port 8080 is the public HTTPS URL for the owner dashboard and `/demo`.
5. Reader checkpoint (M5):
   - Copy the repo to `/home/sprite/cancelby`.
   - Install `pypdf==7.4.2` into `/home/sprite/cancelby/.venv-reader`. Allow PyPI egress only temporarily,
     or copy the wheel in.
   - Restore deny-all egress.
   - Run `sh sprites/reader/run.sh --fingerprint`, then save a NEW checkpoint (e.g. `v2`). Record both values.

## cancelby-core environment
| Variable | Required (live) | Meaning |
|---|---|---|
| `CANCELBY_MODE` | yes (`live`, set by run.sh) | `local` = simulated adapters |
| `CANCELBY_DATA_DIR` | yes (run.sh default `~/cancelby-data/core`) | SQLite + scratch |
| `CANCELBY_OWNER_PASSWORD_HASH` | yes (secret) | `python -m cancelby_core hash-password` |
| `CANCELBY_NOTIFIER_TOKEN_SHA256` | yes | SHA-256 of the notifier token (hash only) |
| `CANCELBY_BOX_FOLDER_ID` | yes | watched Box folder; exports go to its `cancel-by-exports` subfolder |
| `CANCELBY_BOX_GATEWAY_URL` / `CANCELBY_GEMINI_GATEWAY_URL` | no | override discovery (`*_CONNECTOR_URL` also accepted) |
| `CANCELBY_AGENTMAIL_GATEWAY_URL` | no | override AgentMail discovery (provider `agentmail`); without a connector, Sync Inbox reports `not_connected` |
| `CANCELBY_PUBLIC_URL` | recommended | public https origin used to build the Calendar Subscription URL (default: request host, https) |
| `CANCELBY_GATEWAY_DISCOVERY` | no | `off` disables `sprite-env` discovery |
| `CANCELBY_GEMINI_MODEL` | no | default `gemini-2.5-flash` |
| `CANCELBY_READER_SPRITE` + `CANCELBY_READER_CHECKPOINT` | yes (or the explicit commands below) | e.g. `cancelby-reader`, `v2` |
| `CANCELBY_READER_EXEC` / `_RESTORE` / `_FINGERPRINT_CMD` | alternative | JSON argv list or shell-quoted string |
| `CANCELBY_READER_FINGERPRINT` | yes | pinned clean-checkpoint fingerprint |
| `CANCELBY_READER_DIR` | no | default `/home/sprite/cancelby/sprites/reader` |
| `CANCELBY_TRUSTED_PROXIES` | recommended | CIDRs of the Sprites proxy; `X-Forwarded-For` is honoured only from these |
| `CANCELBY_SECURE_COOKIES` | no (default on) | keep on behind HTTPS |
| `CANCELBY_FIXTURES_DIR`, `CANCELBY_CONTRACTS_DIR` | no | default to the repo's `fixtures/`, `contracts/` |
| `FEATURE_OCR`, `CANCELBY_OPT_IN_FALLBACKS`, `CANCELBY_PORT` | no | defaults: off, off, 8080 |
| `CANCELBY_AS_OF` | **must be unset** | test clock only (run.sh unsets it) |

`serve` refuses to start in live mode if a required item is missing. It reports variable names only,
never values. `check-config` also runs the Walking Skeleton self-check: F05 gives 2027-01-16 and WS01
gives 2027-05-31.

## cancelby-notifier environment
| Variable | Required | Meaning |
|---|---|---|
| `CANCELBY_CORE_URL` | yes | core URL: `http://http--cancelby-core--default.sprite.internal` with a notifier→core grant, or the public HTTPS URL |
| `CANCELBY_NOTIFIER_TOKEN` | yes (Sprite secret) | raw bearer token; never in files in the repo |
| `CANCELBY_BOX_LOG_FOLDER_ID` | yes | Box folder for reminder logs |
| `CANCELBY_SYNC_BEFORE_PROJECTION` | no (run.sh default `1`) | core syncs Box before the 8 AM projection |
| `CANCELBY_MODE` | no (default `live`) | `local` = simulated adapters |
| `CANCELBY_DATA_DIR`, `CANCELBY_CONTRACTS_DIR` | no | run.sh defaults |
| `FEATURE_GMAIL`, `FEATURE_CALENDAR` | **keep off** | no Google Workspace connector is attached (L4) |
| `CANCELBY_OWNER_DEMO_EMAIL`, `CANCELBY_DEMO_CALENDAR_ID`, `CANCELBY_DASHBOARD_URL` | only with the flags | |

## Start commands
- Core:
  1. `sh sprites/core/run.sh install`
  2. `fly sprites services register -o <org> -s cancelby-core http --port 8080 --cwd /home/sprite/cancelby -- /bin/sh /home/sprite/cancelby/sprites/core/run.sh`
- Reader: no service. Core invokes `sprites/reader/run.sh` through `sprite-env sprite exec`.
- Notifier:
  1. `sh sprites/notifier/run.sh install`
  2. `fly sprites automations create -o <org> -s cancelby-notifier morning-check --cron '0 8 * * *' --timezone America/New_York --exec --after sleep_if_woken -- /bin/sh /home/sprite/cancelby/sprites/notifier/run.sh`
  3. Run once by hand: `sh sprites/notifier/run.sh manual_demo`.

  The platform's `--after sleep_if_woken` puts the Sprite to sleep after a scheduled wake (L1). The app
  doesn't need to sleep itself.

Optional env files: `~/.cancelby/core.env` and `~/.cancelby/notifier.env` (chmod 600, outside the repo).

## Sprites 2 live reader bridge
Sprites 2 `sprite-env sprite exec` wraps output in JSON and does not forward stdin.
Set these in the live core environment (the deployed core uses /app, with /home/sprite/cancelby linked to /app):
- CANCELBY_READER_EXEC=["/app/.venv-core/bin/python","-B","/app/sprites/core/cancelby_core/connectors/sprite_bridge.py"]
- CANCELBY_READER_FINGERPRINT_CMD=["/app/.venv-core/bin/python","-B","/app/sprites/core/cancelby_core/connectors/sprite_bridge.py","--fingerprint"]

Grant core access with:
- fly sprites grants create -o <org> cancelby-core-reader-exec --source cancelby-core --target cancelby-reader/sprite.exec
- fly sprites grants create -o <org> cancelby-core-reader-restore --source cancelby-core --target cancelby-reader/sprite.restore
