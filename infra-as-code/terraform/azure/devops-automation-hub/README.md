# DevOps Automation Hub

A single Azure VM that hosts DevOps automations and alerting for our clusters. The first service is **Saarthi**, a ChatOps bot that pauses cluster scale-down on request, from Slack now and WhatsApp later, with approval, an audit trail, and automatic resume.

This directory holds **Phase 0**: the hub's foundation infrastructure. The Saarthi bot lives in [`applications/saarthi/`](../../../../applications/saarthi).

## Why this exists

Each cluster has an Azure Automation Account that **stops the whole AKS cluster** on a schedule (weekday evenings, stays down over the weekend) to save cost, and starts it again each morning. When someone needs a cluster kept up for a few days (a load test, a demo), today that means hand-editing the schedule in the portal and remembering to undo it. The bot turns that into one Slack command, with approval, audit, and automatic resume.

**Mechanism:** one PowerShell runbook per account (e.g. `unified-dev-nodepool-scaler`, provisioned by `../../modules/scheduling/azure`) driven by two recurring schedules, `*-scale-up` (`Action=Start`) and `*-scale-down` (`Action=Stop`). A pause = disable the recurring `*-scale-down` schedule for N days, then re-enable it.

## The five accounts the hub manages

| Cluster | Automation Account | Resource group |
|---|---|---|
| digit-lts | `digit-lts-cluster-automation` | `digit-lts` |
| unified-dev | `unified-dev-nodepool-automation` | `unified-dev-rg` |
| unified-qa | `unified-qa-nodepool-automation` | `unified-qa-rg` |
| unified-uat | `unified-uat-nodepool-automation` | `unified-uat-rg` |
| ng-central-dev | `ng-central-dev-nodepool-automation` | `ng-central-dev-rg` |

## Phase 0 (this directory): foundation

- `devops-automation-rg` resource group (Central India)
- `devops-automation-vm` (`Standard_B2s`, Ubuntu 22.04, Docker via cloud-init)
- System-assigned managed identity on the VM
- Custom role `automation-runbook-operator`, assigned to that identity, scoped to the five Automation Accounts only (not subscription Contributor)
- Key Vault for Slack tokens and the webhook; the VM reads secrets, no secrets on disk
- VNet/subnet/NSG; no inbound by default (Socket Mode is outbound-only). Optional SSH from a trusted CIDR.

No app logic yet. This is the only billable step and is applied after review.

## Deploy

```bash
cd infra-as-code/terraform/azure/devops-automation-hub
cp terraform.tfvars.example terraform.tfvars   # set admin_ssh_public_key (and admin_source_cidr if you want SSH)
az account set --subscription githubopensourcefund
terraform init
terraform plan
terraform apply
```

Before first apply, wire remote state in `backend.tf` to the tfstate storage account (see `../remote-state`).

## Roadmap

| Phase | What |
|---|---|
| 0 | Foundation (this directory) |
| 1 | Bot + `/scale pause` on `unified-dev` (Socket Mode, confirm, audit, auto-resume) |
| 2 | All five accounts + `status` / `resume` / `list` + daily digest |
| 3 | Alerting into the same bot (Azure Monitor / Alertmanager) |
| 4 | WhatsApp as a second channel |
| 5 | "Add a skill" template for the next automation |
