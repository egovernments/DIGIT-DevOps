# Terraform in DIGIT-DevOps: rules for Claude Code

Claude Code loads this file when it works on anything under `infra-as-code/terraform/`.
The general best-practice skill is in `.claude/skills/terraform-skill` (vendored upstream).
**Where the skill's generic advice and these DIGIT rules disagree, these rules win.**
How people use all this: [AI-ASSISTED-TERRAFORM.md](AI-ASSISTED-TERRAFORM.md).

## Layout (master)

| Path | What it is |
|---|---|
| `aws/`, `azure/`, `gcp/` | Root modules: one full DIGIT environment per cloud. Partners fork these. |
| `<cloud>/input.yaml` | The values a team fills in. `.tf` files contain `<placeholder>` tokens that `go run ../scripts/init.go` substitutes from it. |
| `<cloud>/remote-state/` | Bootstraps the state backend (bucket / storage account) for that cloud. |
| `modules/<component>/<cloud>/` | Shared modules: `db`, `kubernetes`, `network`, `node-pool`, `scheduling`. |
| `modules/**/tests/*.tftest.hcl` | Unit tests with mocked providers. They run in CI on every PR. |
| `.tflint.hcl` | TFLint config used by CI. |

Who consumes this code:
- **One-click Azure install:** `.github/workflows/digit_install.yml` runs the `azure` root with Terraform **1.11.4**.
- **Partners:** they fork the repo and run the roots themselves, possibly on older Terraform.

## Rules

1. **Version floors.** Keep `required_version = ">= 1.3.0"` in roots and modules. Don't raise it in a feature PR. CI uses 1.11.4 and the tests need 1.7+, but that's CI only. Module provider constraints must match the root that calls them.
2. **Don't break existing environments.**
   - Don't rename resources or change resource names, `count` or `for_each` keys without `moved` blocks.
   - Don't change derived names such as `<environment>-server` or `db-subnet-group-<env>`.
   - A module change is behaviour-neutral unless the PR says otherwise, and the PR must show why.
3. **Destroy must keep working.** The one-click `destroy` action deletes environments. Don't add `prevent_destroy`. Deletion protection stays an opt-in variable that defaults to off.
4. **No secrets in code.** Don't put secrets in `.tf`, `.tfvars` or `input.yaml`, or as variable defaults. Passwords arrive via `-var` / `TF_VAR_*` (one-click gets them from SOPS). Mark them `sensitive = true`, and mark any output that returns them `sensitive` too.
5. **Tests with every module change.** Add or adjust `tests/*.tftest.hcl` in the same PR. Use `mock_provider`. Use `command = plan` for values known from the inputs, and `command = apply` (still mocked) for computed values. Add an `expect_failures` test for every `validation` block. Only add validations for limits the cloud enforces anyway.
6. **Variables and outputs.** Every variable gets a `description` and an explicit `type`. Types must accept what the roots pass today: `input.yaml` values arrive as strings, and `"20"` converts to a number fine.
7. **Security scanner (Trivy).**
   - The config lives in `.trivy/` (`terraform.trivyignore.yaml`, `trivy.yaml`).
   - Prefer fixing a finding. If you accept one instead, add an inline `#trivy:ignore:<ID>` directly above the resource, with a comment explaining why.
   - Trivy runs from `.github/workflows/trivy-terraform-scan.yml`.
8. **Lock files.**
   - Commit root `.terraform.lock.hcl` files. Never commit module lock files or `.terraform/`.
   - Provider and Terraform upgrades go in their own PR.
9. **Never run `apply` or `destroy` from a laptop against a shared or partner environment.** `plan` is fine. Deploys go through CI with a reviewed plan.
10. **Don't commit rendered roots.** Output of `init.go` with real values stays local or in a scratch copy.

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

To validate a root without changing tracked files, copy `infra-as-code/terraform` to a temp folder, run `go run ../scripts/init.go` in the copy's `<cloud>/`, then run `terraform init -backend=false && terraform validate`.

## What these checks cannot see

Mocked tests and `plan` do not look at the real cloud. Name clashes (an RDS identifier, an Azure server name, which must be unique across Azure, a Cloud SQL name) and overlapping CIDR ranges only fail at `apply`. One-click checks the Azure Postgres name before Terraform runs. Nothing checks CIDR overlaps yet. Say so in reviews instead of claiming the tests cover it.
