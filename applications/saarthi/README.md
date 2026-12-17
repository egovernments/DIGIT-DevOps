# Saarthi (Phase 1)

**Saarthi** is a Slack ChatOps bot that pauses and resumes cluster scale-down on request, with approval, an audit trail, and automatic resume. Runs on the hub VM (infra in `infra-as-code/terraform/azure/devops-automation-hub`), talks to Slack over **Socket Mode** (outbound only, no inbound port), and acts on Azure with the VM's **managed identity** (no cloud credentials on disk).

## Commands

| Command | Does |
|---|---|
| `/scale pause <cluster> <duration> [reason]` | Disables the cluster's `*-scale-down` schedule for the duration (`3d`, `12h`, `2d6h`), after a confirm |
| `/scale resume <cluster>` | Re-enables scale-down now |
| `/scale status` | Lists active pauses and when each auto-resumes |
| `/scale list` | Lists clusters and their next scale-down |

Each function is also registered as its own slash command so it shows on a separate, prefilling line in Slack's `/` autocomplete: `/scale-pause`, `/scale-resume`, `/scale-status`, `/scale-list` (same handlers, the leading subcommand is implied). `/scale <sub>` still works.

Pause and resume are gated by `ALLOWLIST` (Slack user IDs) and a confirm button. Every action is written to `data/audit.jsonl` and echoed to the channel. Pauses are persisted to `data/pauses.json`, so auto-resume survives a restart.

## How "pause" works

Each cluster's Automation Account runs a `*-nodepool-scaler` runbook on two schedules: `*-scale-up` (Start) and `*-scale-down` (Stop). A pause disables the `*-scale-down` schedule; at expiry the bot re-enables it. The runbook is never modified. Cluster -> account -> schedule mapping is in `clusters.yaml`.

## Configuration

See `.env.example`. With `KEY_VAULT_NAME` set, the Slack bot/app tokens are read from Key Vault (`slack-bot-token`, `slack-app-token`) using the VM identity, so no Slack secrets live on the box.

## Build (CI)

The image is built by the central reusable engine, not on the VM. `build/build-config.yml` maps `saarthi` -> `applications/saarthi`, and `.github/workflows/code-build-saarthi.yaml` calls `reusable-build.yaml@reusable-build-v1` on push to `master` (or manual dispatch), pushing multi-arch `egovio/saarthi:<branch>-<sha>` with a Trivy gate and cosign signing.

## Run

The VM pulls the CI image (no local build). Set the tag in `.env`:

```bash
cp .env.example .env     # set ALLOWLIST, KEY_VAULT_NAME, BOT_NAME, SAARTHI_TAG
docker compose pull
docker compose up -d
docker compose logs -f
```

`SAARTHI_TAG` is the tag the CI build published (e.g. `master-ab12cd3`); update it and re-run `pull && up -d` to deploy a new build.

Requires the hub VM's managed identity to hold `automation-runbook-operator` on the five Automation Accounts (provisioned in `infra-as-code/terraform/azure/devops-automation-hub`) and `Key Vault Secrets User` on the vault.

## Slack app setup (one time)

1. api.slack.com/apps -> Create New App -> From scratch -> name it **Saarthi**.
2. Socket Mode -> enable -> app-level token (`xapp-`, scope `connections:write`).
3. OAuth & Permissions -> bot scopes `commands`, `chat:write` -> Install -> bot token (`xoxb-`).
4. Slash Commands -> create `/scale` and the per-function commands `/scale-pause`, `/scale-resume`, `/scale-status`, `/scale-list` (Socket Mode needs no request URL; set a usage hint on each so it prefills).
5. Interactivity -> on (delivered over Socket Mode; no request URL needed).
6. Put `xoxb-` and `xapp-` in Key Vault as `slack-bot-token` / `slack-app-token`.
