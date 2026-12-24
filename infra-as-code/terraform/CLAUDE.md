# Terraform on the unified-dev branch: rules for Claude Code

Claude Code loads this file when it works on anything under `infra-as-code/terraform/`.
The general best-practice skill is in `.claude/skills/terraform-skill` (vendored upstream).
**Where the skill's generic advice and these DIGIT rules disagree, these rules win.**
How people use all this: [AI-ASSISTED-TERRAFORM.md](AI-ASSISTED-TERRAFORM.md).

> **This branch manages a live environment.** `unified-dev-azure/` is the real
> unified-dev AKS cluster, Postgres, VNet and NAT, with remote state in Azure Storage
> (`unified-dev-rg` / `tfstatee6xu8` / `unified-dev-container`). Treat every change as
> a production change for the dev environment: plan first, read the plan, and avoid
> anything that replaces a resource unless that is the explicit goal.

## Layout (unified-dev)

| Path | What it is |
|---|---|
| `unified-dev-azure/` | **Live root** for the unified-dev environment (AKS + node pools, Postgres Flexible Server, VNet/subnets, NAT, private DNS, optional scheduling). Concrete values, no placeholders. `input.yaml` holds the environment's settings. |
| `unified-dev-azure/remote-state/` | Bootstraps the state storage account/container. |
| `unified-dev-aws/` | Earlier AWS root (EKS, Karpenter, CloudWatch). Last changed 2026-08-19. Check with the DevOps team before changing it. |
| `modules/<component>/<cloud>/` | Shared modules on this branch: `db`, `kubernetes`, `network`, `scheduling`. They differ from master's modules, so don't copy changes across branches blindly. |
| `modules/**/tests/*.tftest.hcl` | Unit tests with mocked providers, run in CI on PRs to this branch. |
| `.tflint.hcl` | TFLint config used by CI. |

The other unified environments (qa, uat) have their own branches and their own Terraform. A change here doesn't reach them.

## Known gaps on this branch

- `unified-dev-azure` has **no `required_version`, no provider version constraints and no `.terraform.lock.hcl`**. Whoever runs it gets whatever azurerm version is newest, so a major provider release can change the plan unexpectedly. Pinning them is worth its own PR. Do it with a plan showing **no changes** against the live state.
- There is no deploy workflow. The root is applied by hand by the DevOps team.

## Rules

1. **Plan before anything.** Never run `apply` or `destroy` on `unified-dev-azure` from Claude. A human runs `apply` after reading the plan. Use `terraform plan -lock=false` for read-only checks so you don't hold the state lock.
2. **No replacements by accident.**
   - Don't rename resources, change names (`${var.resource_group}-*`, `${var.environment}-*`) or change `count`/`for_each` keys without `moved` blocks.
   - Watch for `forces replacement` in plans for AKS, node pools, Postgres, subnets and the VNet. Replacing those means downtime or data loss.
3. **Module changes are behaviour-neutral unless the PR says otherwise.** The PR shows how that was checked: tests, plus a plan if credentials are available.
4. **Version floors.** Don't add a `required_version` higher than what the team runs. Module provider constraints must not conflict with the root.
5. **No secrets in code.** Don't put secrets in `.tf`, `input.yaml` or variable defaults. The DB password arrives via `-var` / `TF_VAR_db_password`. Mark it `sensitive`, and mark any output that returns it `sensitive` too.
6. **Tests with every module change.** Add or adjust `tests/*.tftest.hcl` in the same PR. Use `mock_provider`, and `command = plan` for values known from the inputs. Add an `expect_failures` test for every `validation` block. Validations must accept the live values in `input.yaml` and `variables.tf`.
7. **Variables and outputs.** Every variable gets a `description` and an explicit `type` that accepts what the root passes today.
8. **Lock files.** Never commit module lock files or `.terraform/`. Provider and Terraform upgrades go in their own PR.
9. **Kubernetes upgrades.** `kubernetes_version` drives the control plane and every node pool through `orchestrator_version`. Upgrade one minor version at a time, and check PDBs and quota before rolling nodes. See `unified-dev-azure/README.md`.

## Local checks (same as CI)

From inside one module folder, e.g. `modules/db/azure`:

```bash
terraform fmt -check -recursive
terraform init -backend=false
terraform validate
tflint --init --config "$(git rev-parse --show-toplevel)/infra-as-code/terraform/.tflint.hcl"
tflint --config "$(git rev-parse --show-toplevel)/infra-as-code/terraform/.tflint.hcl"
terraform test
```

Root without touching state: `cd unified-dev-azure && terraform init -backend=false && terraform validate`.
Read-only plan against the live environment (needs Azure access and `TF_VAR_db_password`): `terraform init && terraform plan -lock=false`.

## What these checks cannot see

Mocked tests don't look at the real cloud. Name clashes and overlapping CIDR ranges only fail at `apply`. Only a real `plan` against the live state shows replacements and drift. Say so in reviews instead of claiming the tests cover it.
