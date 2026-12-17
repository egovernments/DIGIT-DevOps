# Saarthi (Phase 1)

**Saarthi** is a Slack ChatOps bot that pauses and resumes cluster scale-down on request, with approval, an audit trail, and automatic resume. Runs on the hub VM (infra in `infra-as-code/terraform/azure/devops-automation-hub`), talks to Slack over **Socket Mode** (outbound only, no inbound port), and acts on Azure with the VM's **managed identity** (no cloud credentials on disk).

## Commands

| Command | Does |
|---|---|
| `/scale pause <cluster> <duration> [reason]` | Disables the cluster's `*-scale-down` schedule for the duration (`3d`, `12h`, `2d6h`), after a confirm |
| `/scale resume <cluster>` | Re-enables scale-down now |
| `/scale status` | Lists active pauses and when each auto-resumes |
| `/scale list` | Lists clusters and their next scale-down |

Pause and resume are gated by `ALLOWLIST` (Slack user IDs) and a confirm button. Every action is written to `data/audit.jsonl` and echoed to the channel. Pauses are persisted to `data/pauses.json`, so auto-resume survives a restart.

## How "pause" works

Each cluster's Automation Account runs a `*-nodepool-scaler` runbook on two schedules: `*-scale-up` (Start) and `*-scale-down` (Stop). A pause disables the `*-scale-down` schedule; at expiry the bot re-enables it. The runbook is never modified. Cluster -> account -> schedule mapping is in `clusters.yaml`.

## Configuration

See `.env.example`. With `KEY_VAULT_NAME` set, the Slack bot/app tokens are read from Key Vault (`slack-bot-token`, `slack-app-token`) using the VM identity, so no Slack secrets live on the box.

## Run

```bash
cp .env.example .env     # set ALLOWLIST, KEY_VAULT_NAME, BOT_NAME
docker compose up -d --build
docker compose logs -f
```

Requires the hub VM's managed identity to hold `automation-runbook-operator` on the five Automation Accounts (provisioned in `infra-as-code/terraform/azure/devops-automation-hub`) and `Key Vault Secrets User` on the vault.

## Slack app setup (one time)

1. api.slack.com/apps -> Create New App -> From scratch -> name it **Saarthi**.
2. Socket Mode -> enable -> app-level token (`xapp-`, scope `connections:write`).
3. OAuth & Permissions -> bot scopes `commands`, `chat:write` -> Install -> bot token (`xoxb-`).
4. Slash Commands -> create `/scale`.
5. Interactivity -> on (delivered over Socket Mode; no request URL needed).
6. Put `xoxb-` and `xapp-` in Key Vault as `slack-bot-token` / `slack-app-token`.
