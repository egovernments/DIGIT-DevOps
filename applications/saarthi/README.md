# Saarthi

**Saarthi** is a Slack ChatOps bot for cluster scale-down/scale-up scheduling. It runs on the hub VM (infra in `infra-as-code/terraform/azure/devops-automation-hub`), talks to Slack over **Socket Mode** (outbound only, no inbound port), and acts on Azure with the VM's **managed identity** (no cloud credentials on disk).

## One command, plain English

Everything is under a single slash command, `/action`, parsed from natural language. Every mutating action asks for a **Confirm / Cancel** before it runs.

| Say | Does |
|---|---|
| `/action pause <cluster> <duration> [reason]` | Hold scale-down for a while (`2d`, `12h`, `2d6h`), then auto-resume |
| `/action resume <cluster>` | Restore the regular schedule now |
| `/action change <cluster> scale-down to <when>` | Move the next scale-down to a one-off time |
| `/action change <cluster> scale-up to <when>` | Move the next scale-up to a one-off time |
| `/action status` | Active pauses and reschedules |
| `/action list` | Clusters, next scale-down / scale-up |

The parser is tolerant of wording and order, e.g. all of these work:

```
/action change unified-dev scale-down to 19 Dec 2:30 AM
/action change unified-dev scale-down to 19th dec 2.30am
/action scale-down unified-dev change to 19 dec 2:30 AM
/action change unified-dev scale-up to 19 dec 6am
/action pause unified-dev 2d health team testing
```

Times are read in IST. Accepted time forms include `2:30 AM`, `2.30am`, `2:30am`, `02:30`; dates like `19 Dec`, `19th dec`, `12/19`. A missing year defaults to the nearest future one.

## How "change" works (one-off reschedule)

Each cluster's Automation Account runs one runbook on two recurring schedules: scale-up (`Action=Start`) and scale-down (`Action=Stop`). Azure can't move a single occurrence of a recurring schedule, so a reschedule is composed:

1. **Suppress** the next regular occurrence (disable the recurring schedule).
2. **Create a one-off** `<cluster>-oneoff-{stop,start}-<ts>` (a OneTime schedule) at the new time, linked to the same runbook with the same parameters.
3. **Auto-restore** the recurring schedule shortly after `max(original slot, new time)`, so it rolls forward to its next normal occurrence with no double-fire.

The runbook is idempotent (already-Stopped/Running is a no-op), which is the safety net. A reschedule only moves the **single next** occurrence; to hold longer, use `pause`. Pauses and reschedules are persisted to `data/overrides.json` and reloaded on startup, so auto-restore survives a restart.

## How "pause" works

A pause just disables the `scale-down` schedule and arms an auto-resume timer; at expiry the bot re-enables it. The runbook is never modified.

## Layout

```
app/            Python package (python -m app)
  bot.py          Bolt wiring: /action handler + confirm/cancel actions
  parser.py       plain-English command parser
  blocks.py       Slack Block Kit builders (confirm cards, status, list, help)
  actions.py      orchestration: pause / resume / reschedule / auto-restore
  azure_ops.py    Azure Automation: schedules, one-offs, recurrence math
  scheduler.py    APScheduler background timers
  store.py        JSON persistence of active overrides (+ legacy migration)
  audit.py        append-only audit log
  config.py       settings + Key Vault secret access
config/
  clusters.yaml   cluster -> account / schedule / runbook mapping
assets/           app icon
```

Cluster -> account -> schedule -> runbook mapping is in `config/clusters.yaml`. unified-* use `*-scale-down`/`*-scale-up` on the `*-nodepool-scaler` runbook; digit-lts uses `*-cluster-stop`/`*-cluster-start` on `digit-lts-cluster-power`.

## Configuration

See `.env.example`. With `KEY_VAULT_NAME` set, the Slack bot/app tokens are read from Key Vault (`slack-bot-token`, `slack-app-token`) using the VM identity, so no Slack secrets live on the box. The VM identity holds the custom role `automation-runbook-operator` (schedules read/write/delete, jobSchedules read/write, runbooks/jobs) on the five Automation Accounts, and `Key Vault Secrets User` on the vault.

## Build (CI)

The image is built by the central reusable engine, not on the VM. `build/build-config.yml` maps `saarthi` -> `applications/saarthi`, and `.github/workflows/code-build-saarthi.yaml` calls `reusable-build.yaml@reusable-build-v1` on push to `master` (or manual dispatch), pushing multi-arch `egovio/saarthi:<branch>-<sha>` with a Trivy gate and cosign signing, then auto-deploys to the VM.

## Run

The VM pulls the CI image (no local build). Set the tag in `.env`:

```bash
cp .env.example .env     # set ALLOWLIST, KEY_VAULT_NAME, BOT_NAME, SAARTHI_TAG
docker compose pull
docker compose up -d
docker compose logs -f
```

`SAARTHI_TAG` is the tag the CI build published (e.g. `master-ab12cd3`). On merge to `master`, the deploy job sets it and rolls the container automatically.

## Slack app setup (one time)

1. api.slack.com/apps -> Create New App -> From scratch -> name it **Saarthi**.
2. Socket Mode -> enable -> app-level token (`xapp-`, scope `connections:write`).
3. OAuth & Permissions -> bot scopes `commands`, `chat:write` -> Install -> bot token (`xoxb-`).
4. Slash Commands -> create a single command **`/action`** (Socket Mode needs no request URL). Suggested hint: `pause|resume|change|status|list ...`.
5. Interactivity -> on (delivered over Socket Mode; no request URL needed).
6. Put `xoxb-` and `xapp-` in Key Vault as `slack-bot-token` / `slack-app-token`.
