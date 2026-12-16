# AI-assisted Terraform in DIGIT-DevOps

How to use Claude Code with the **terraform-skill** on our infrastructure code.
It covers what the skill is, how to set it up (mostly nothing to do), how to ask for work, and how it connects to CI.

---

## 1. What it is (and isn't)

| | |
|---|---|
| **What it is** | A set of Terraform best-practice instructions ([antonbabenko/terraform-skill](https://github.com/antonbabenko/terraform-skill), Apache-2.0). Claude Code reads them automatically whenever it writes, reviews or debugs Terraform in this repo. |
| **What it gives you** | Code from Claude that follows a consistent playbook: typed variables, `versions.tf`, mocked tests, safe refactors with `moved` blocks, secret handling, CI patterns. Each answer ends with a short "contract" listing assumptions, risks, validation commands and rollback notes. |
| **What it is not** | It doesn't run anything by itself or deploy. It doesn't know our environments unless you tell it, and it can't replace review. The checks that run on PRs are plain GitHub Actions (section 5). |

Three pieces live in the repo:

| File | Purpose |
|---|---|
| `.claude/skills/terraform-skill/` | The skill, copied unmodified from upstream and pinned to one commit (see `UPSTREAM.md`). |
| `infra-as-code/terraform/CLAUDE.md` | **DIGIT rules** that override the generic advice: version floors, "don't break existing environments", destroy must keep working, no secrets, tests with every change. |
| `.github/workflows/terraform-modules-ci.yml` | The PR check: fmt, validate, tflint and `terraform test` for every module. |

---

## 2. Set-up

### Required: Claude Code

1. Install Claude Code ([docs](https://code.claude.com/docs/en/overview)) and sign in with your eGov account.
2. Clone DIGIT-DevOps and start Claude Code **from the repo root**:
   ```bash
   git clone https://github.com/egovernments/DIGIT-DevOps.git
   cd DIGIT-DevOps
   claude
   ```
3. That's it. The skill is picked up from `.claude/skills/` automatically, and nothing needs installing.

The skill, `CLAUDE.md` and this guide are on **`master`** and **`unified-dev`**. Each branch's `infra-as-code/terraform/CLAUDE.md` describes that branch's layout, so check out the branch you are changing before starting `claude`.

Check it is loaded: type `/terraform-skill`, or ask *"Which skills do you have for Terraform?"*. If it is missing, make sure you started `claude` inside the repo, on a branch that contains `.claude/skills/terraform-skill`.

> Don't also install the plugin version (`/plugin install terraform-skill@antonbabenko`). You would get two copies, possibly at different versions. The repo copy is the one we review and pin.

### Optional: Terraform MCP server (more accurate tests)

The skill checks provider schemas through HashiCorp's Terraform MCP server when it is available, for example to know whether a block is a list or a set before writing a test assertion. It needs Docker:

```bash
claude mcp add terraform -- docker run -i --rm hashicorp/terraform-mcp-server:1.4.1
```

It only reads public Terraform Registry docs and needs no credentials. Pin a tag and never use `:latest`.

### Optional: local tools to run the checks yourself

```bash
brew install terraform tflint      # Terraform 1.11.x matches CI
```

---

## 3. How to ask for work

Start Claude Code in the repo, then describe the task in plain English. Be specific about **which cloud, which module and which branch**. Claude reads `CLAUDE.md` and the skill on its own.

### Example prompts

| You want to… | Ask |
|---|---|
| Add a feature to a module | *"In `modules/db/azure`, add an optional `high_availability` input (default off) for zone-redundant HA. Keep it behaviour-neutral by default and add tests."* |
| Add tests to a module | *"Add mocked `terraform test` coverage for `modules/network/aws`: private subnets, NAT, and CIDR inputs. Include a failing-input test."* |
| Review a PR | *"Review the Terraform changes in this branch against `CLAUDE.md`. Flag anything that would recreate a resource in an existing environment."* |
| Refactor safely | *"Rename `aws_db_instance.rds_postgres` to `aws_db_instance.this` without destroying it."* (expect a `moved` block) |
| Understand a plan | *"Here is `terraform plan` output for azure: why does it replace the AKS cluster?"* (paste the plan with secrets removed) |
| Fix a security finding | *"Trivy reports AZU-0019 on `modules/db/azure`. Fix it, or add a justified inline ignore if fixing breaks one-click."* |
| Upgrade a provider | *"Bump azurerm from 5.x to the next major in the azure root and modules, in its own PR, and list breaking changes that affect us."* |

### What a good answer looks like

The skill makes Claude end Terraform answers with:

1. **Assumptions and version floor:** Terraform version, providers, backend, where it runs.
2. **Risk addressed:** for example identity churn (resource recreation), secret exposure, blast radius, testing gaps.
3. **Chosen fix and trade-offs.**
4. **Validation plan:** the exact commands to run.
5. **Rollback notes:** for anything that changes state.

If any of these is missing for a non-trivial change, ask for it.

### Tips

- Tell Claude what is live: *"This module is used by the unified-dev environment, which is running."* It will be more careful about recreation.
- Ask for `plan`, never `apply`. Rule 9 in `CLAUDE.md` forbids applying from a laptop to shared environments. Claude will refuse unless you insist, and you shouldn't.
- Don't paste secrets, `tfvars` with passwords, or state files into the chat. Redact first.
- You are responsible for what you merge. Read the diff and the plan.

---

## 4. Rules Claude follows here (summary of `CLAUDE.md`)

- `required_version >= 1.3.0`. Partners may run older Terraform.
- Never rename resources or change derived names without `moved` blocks.
- No `prevent_destroy`. Deletion protection stays opt-in, so one-click destroy keeps working.
- No secrets in code or defaults. Passwords are `sensitive`.
- Every module change comes with tests in the same PR.
- Provider and Terraform upgrades go in their own PR.
- Commit root lock files, never module lock files.

---

## 5. How this connects to CI

The skill helps write the code and tests. **GitHub Actions enforces them on every PR.**

```
PR touching infra-as-code/terraform/modules/**
 └─ one job per module/cloud (e.g. db/azure, network/aws …)
     ├─ terraform fmt -check      formatting
     ├─ terraform init/validate   syntax, types, references
     ├─ tflint                    provider-specific mistakes
     └─ terraform test            mocked unit tests (no cloud credentials, no cost)
```

- Security scanning stays in `trivy-terraform-scan.yml`, and deploying stays in `digit_install.yml`. Neither is changed by this.
- The checks run on PRs to any branch **that contains the workflow and tests**. Older long-lived branches need them ported first.
- Run the same checks locally: see "Local checks" in `CLAUDE.md`.

### When the PR check fails

| Failing step | What to do |
|---|---|
| `terraform fmt` | Run `terraform fmt -recursive` in the module and commit. |
| `validate` | Read the error, usually a typo, a wrong type or a missing variable. Ask Claude: *"Fix this validate error: <paste>"*. |
| `tflint` | Fix it. If the rule really doesn't fit DIGIT (for example `prevent_destroy`), disable it in `.tflint.hcl` with a comment, in a reviewed PR. |
| `terraform test` | A test caught a behaviour change. Either the change is wrong, or it's intended and the test must be updated **with the reason in the PR**. Never delete a test just to make CI green. |

### Adding a new module

1. Create `modules/<component>/<cloud>/` with `main.tf`, `variables.tf`, `outputs.tf`, `versions.tf`.
2. Add `tests/<component>.tftest.hcl` with `mock_provider`.
3. Add the module to the matrix in `.github/workflows/terraform-modules-ci.yml`.
4. Prompt: *"Create module X following `CLAUDE.md` and add it to the module checks."*

---

## 6. What it can't do

- **It doesn't see the real cloud.** Mocked tests and `plan` won't detect an existing database with the same name or an overlapping CIDR range. Those fail at `apply`. On master, one-click checks the Azure Postgres name up front. Nothing checks CIDR overlaps yet.
- **Mocks prove our logic, not provider behaviour.** A green test doesn't guarantee the cloud accepts the values.
- **It can be wrong.** Treat its output like a colleague's PR: review the diff and run the plan.

---

## 7. Updating the skill

Follow `.claude/skills/terraform-skill/UPSTREAM.md`:
1. Review the upstream changes.
2. Copy the new commit in unchanged and update the pinned commit.
3. Open a separate PR.

Don't edit the skill files by hand. Put DIGIT-specific guidance in `infra-as-code/terraform/CLAUDE.md` instead.

---

## FAQ

**Do I need cloud credentials to use it?** No, not for writing code or running the tests. Only for a real `plan`.

**Does it work in other editors?** The skill folder follows the open Agent Skills format. GitHub Copilot also reads `.claude/skills/`, and Cursor and others can use it with their own setup (see the upstream README). `CLAUDE.md` is specific to Claude Code.

**Where does my code go?** Only to Claude, under eGov's Claude organisation settings, like any Claude Code session. The skill itself sends nothing anywhere.

**Who owns this?** The DevOps team. Propose changes to the rules by PR to `infra-as-code/terraform/CLAUDE.md`.
