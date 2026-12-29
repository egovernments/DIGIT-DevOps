# PR guardrails: env-guard and chart-guard

Pull requests to the environment branches of **DIGIT-DevOps** (`unified-dev`, `unified-qa`,
`uat-saas`, `digit-lts`, `unified-sandbox`) and to **helm-charts** `master` are checked by a bot.
It sorts every PR into one of three outcomes:

| Label | Outcome | What happens |
|---|---|---|
| `env-guard/auto` · `chart-guard/auto` | ✅ **Self-service** | Every change follows a pattern that already exists. The bot approves and merges once the other checks pass. No DevOps time. |
| `env-guard/devops-review` · `chart-guard/devops-review` | 👀 **DevOps review** | At least one change touches security, cost, shared platform or something new. A DevOps code owner reviews it. |
| `env-guard/blocked` · `chart-guard/blocked` | ⛔ **Blocked** | A hard error: invalid YAML, a plaintext secret, a request above its limit, a `latest` tag, a hand edit to a tag Kargo owns. Fix it and push again. |

The bot posts **one comment** per PR (updated on every push) that lists each change and why it
landed where it did, plus the resource change of every service it touches.

> **Status:** enforced on **unified-dev** and **unified-qa** from Mon 21 Dec 2026: the bot merges ✅
> PRs itself. **uat-saas**, **digit-lts** and **unified-sandbox** follow on Wed 23 Dec; until then the
> bot only comments and labels there and DevOps merges. The rollout plan is at the end.

---

## For developers

### What merges by itself ✅

| Change | Where | Limits |
|---|---|---|
| **Onboard your own service** | env file block + Kargo `services[]` entry + `egov-service-host` entry (unified-dev/qa, digit-lts); ApplicationSet `- name:` list entry (uat-saas, digit-lts, legacy appsets); `deployment.apps` entry + block + Kargo pipelines service (unified-sandbox) | Copy an existing service in the same file: use only chart-structure keys (`ingress`, `initContainers`, `image`, `resources`, …) that another service there already uses. Size ≤ 1Gi memory, 1 CPU, 1 replica. Ingress only `enabled` / `zuul` / `gateway`. |
| **Resources** of an existing service | `replicas`, `memory_*`, `cpu_*`, `heap`, `resources:` | Per PR, per service, **× replicas**: memory ≤ **+512Mi**, CPU ≤ **+200m** (requests and limits). ≤ +1Gi / +400m over 7 days. Per pod ≤ 2Gi / 1 CPU (dev, qa, sandbox) or 4Gi / 2 CPU (uat-saas, digit-lts). |
| **Turn a shared Secret on for your namespace** | `cluster-configs.secrets.<name>` in your env file: only `name` and `namespace` | The namespace is one this environment deploys to (an env file's namespace or an Argo CD app's destination; not a platform namespace); the name is the chart default; the values are already in the env's `-secrets.yaml`, in this PR or already merged on the branch; the namespace form (one value or a list) matches the chart default. Turning off a Secret nothing in the file reads is also self-service. Secret **values**, renames, other namespaces, or a Secret with no values → 👀 `secret-ref` / `cluster-configs`. |
| **Product env vars and hosts** (3.0 product files `digit-3.0/*.yaml`) | a service's `extraEnv`; the file's own `cluster-configs.configmaps.egov-config` / `egov-service-host` `data` entries: add, change or **remove** | unified-dev, unified-qa. A `configMapKeyRef` must name a key this file's ConfigMap defines; a removed key must not be read by a service in the file; a host must be `http://<service>.<namespace>:<port>/` in a namespace this environment uses, not a platform one. Secret-like env vars and keys → 👀. |
| **Probes** | `healthChecks`, `*Probe`, timings | — |
| **Image tag / chart version** | only for services Kargo does **not** promote | not `latest` / `master` / `main` / `develop` |
| **App config** of an existing service (env vars, flags) | unified-dev, unified-qa, digit-lts | not auth, exposure, secrets, data or privilege keys (list below) |
| **Kargo service settings** | `allowTags`, `extraAllowTags`, `freightCreationPolicy`, `imageSelectionStrategy`, `discoveryLimit`, `interval`, `cacheByTag`, `dbMigration` | unified-dev, unified-qa, digit-lts |
| **helm-charts** | appVersion / version / description bumps; `common` dependency bump in the same major; values of an existing chart; README | resource defaults within +512Mi / +200m |
| **New chart** in helm-charts | `charts/digit3/<module>/<name>/` with `Chart.yaml`, `values.yaml`, `README.md`, one-line templates (`{{- template "common.deployment" . -}}`), and its `first_party` line in `licences.yaml` | only `common` as dependency, bare or `egovio/` image, `gateway/route-auth: protected` only, ≤ 1Gi / 1 CPU / 1 replica, structure used by another chart in the module |

### What always needs DevOps 👀

- **New services in platform areas**: backbone, monitoring, analytics, security, and any
  open-source/third-party software (Kong, Keycloak, Vault/OpenBao, Postgres, Redis/Valkey, Kafka,
  MinIO/SeaweedFS, Elasticsearch/Kibana, Prometheus/Grafana/Jaeger, Superset/ClickHouse/Metabase,
  PostHog, Kyverno/Kubescape, Argo/Kargo, Inji/walt.id, …). The full list is
  `protected_services` in [policy.yaml](../../.github/env-guard/policy.yaml).
- **Security and exposure**: auth / OTP / Keycloak / OAuth / login, CORS, CSP, allowlists,
  open endpoints, Kong or gateway routes, ingress hosts, paths and annotations, TLS/certs,
  secrets and tokens, RBAC, service accounts, `securityContext`, host network/paths/ports,
  `LoadBalancer`/`NodePort`.
- **Cost and data**: anything above the resource limits, storage/volumes/PVCs, retention, backups,
  DB connection settings, Flyway, HPA/autoscaling, node selectors/tolerations/affinity, sidecars
  (`extraContainers`, `extraInitContainers`), `java-args`, debug flags.
- **Shared configuration**: `global`, `cluster-configs` (other than adding your own
  `egov-service-host` entry, or turning a Secret on for your namespace as above), secrets files, Argo CD Applications / AppProjects / ApplicationSet
  templates, Kargo project settings (stages, teams, git, Argo CD), new Kargo projects, Terraform,
  `.github`, CODEOWNERS.
- **Removals**: deleting a file, a service, a key, or shrinking a list. (Helm *replaces* lists,
  so a shorter list silently drops values.)
- **Anything new**: a chart-structure key no other service in the file uses, the first service in
  a new file, a new chart repository, a Kargo `deploy.layout: cluster`, a namespace the project
  does not use.
- **A second copy of a service**: a new service whose name already runs from another file of
  the same kind on the branch (another product's env file, ApplicationSet or Kargo project), for
  example `beneficiary-idgen` in both `hcm-3.0.yaml` and `unified-health-dev.yaml`. In helm-charts:
  any chart whose name or image also exists in another module (`core/vc` and `lpms/vc`). Two copies
  can clash on database tables, Kafka topics and routes, and cost twice. If you only need to call
  the service, use the running one through `egov-service-host`.
- **Secrets your service reads that this environment does not create for its namespace** (see
  *Secrets are per environment* below).
- **Big PRs**: more than 25 files or 10 services (helm-charts: 5 charts). Split them.
- **Stricter branches**: on `uat-saas` and `unified-sandbox` (customer UAT and the public
  try.digit.org) every config value change is reviewed; only onboarding, resources within limits and
  probes are self-service.
- **Fork PRs**: a PR from a fork is never merged by the bot. Even when every change is
  self-service, it goes to a DevOps code owner. Push your branch to this repo to get ✅.

### Blocked ⛔ and how to fix it

| Rule | Fix |
|---|---|
| `use-kargo` | Kargo promotes this service in this file and overwrites hand edits. Promote in Kargo instead (below), then close the PR. |
| `yaml` | The file does not parse. Run `python3 -c "import yaml,sys; list(yaml.safe_load_all(open(sys.argv[1])))" <file>`. |
| `secret` / `sops` | A credential is in plain text, or a `*-secrets.yaml` file lost its SOPS encryption. Remove it, rotate the credential if it was ever pushed, and add it with `sops`. |
| `resources` | A request is larger than its limit, a value is not a quantity, or `-Xmx` is not below `memory_limits`. |
| `tag` | `latest`/`master`/`main`/`develop` move; pin a build tag such as `master-1a2b3c4`. |

If you believe the block is wrong, ask DevOps. A DevOps owner can add the
`env-guard/override` (`chart-guard/override`) label, which turns the block into a normal DevOps review.
Only the owners on the catch-all `*` line of the target branch's CODEOWNERS count (master's `*` line
if the branch has none); per-file owners cannot override. When that line names a team (today
`@egovernments/egov-devops` on DIGIT-DevOps), the label must come from a repo admin, because the
workflow token cannot read a closed team's members. An override never makes a PR ✅:
a person still reviews and merges it.

### Secrets are per environment

Read this before you add a `secretKeyRef`, `envFrom.secretRef`, volume `secretName` or
`imagePullSecrets` entry (people and AI assistants alike).

- A Secret exists only in the namespaces and environments that create it. `cluster-configs`
  creates them: the chart defaults in `deploy-as-code/helm/charts/cluster-configs/values.yaml`,
  changed per env file under `cluster-configs.secrets` (`null` turns one off), with the values in
  the env's SOPS `-secrets.yaml`.
- The same credentials can have **a different Secret name, or live in a different namespace**, in
  another environment. A name that works on test-lts may not exist for `crest` on crest-lts.
- So reference only a Secret this env file creates **for your namespace**. If you need the same
  values as another service, ask DevOps to replicate them: add
  `cluster-configs.secrets.<name>` with `namespace: [<your namespace>]` in your env file and the
  values in its `-secrets.yaml`. Do not rely on a Secret someone created by hand.
- env-guard checks this: a reference to a Secret the environment turns off, does not create, or
  creates only in another namespace gets 👀 `secret-ref`. Your service's own Secret (same name as
  the service) is fine.

Example (DIGIT-DevOps#6318, #6389): `crest` on digit-lts reads `vault-approle`, which the chart
default creates only in `egov`. #6389 turned it on for `crest` with
`cluster-configs.secrets.vault-approle: {name: vault-approle, namespace: [crest]}`. That part is
self-service, but the `cluster-configs-crest` app reads only `crest-lts.yaml` and
`crest-lts-secrets.yaml`, and the latter has no `vault-approle` values, so nothing is rendered and
`crest` still depends on a Secret made by hand. Complete fix: add the `vault-approle` values to
`crest-lts-secrets.yaml` (DevOps, SOPS) in the same PR.

### Reading the bot's comment

- The first line is the verdict, the next line says **what happens next**.
- ⛔ *Must fix* and 👀 *Needs a DevOps decision* list the items; *What you can do* gives the fix
  per rule. Self-service items are folded away under ✅.
- The bot re-checks on every push and edits the same comment.
- Deleting files never blocks a PR (⛔); it only asks for a DevOps review (👀).

### Recipes

**Onboard a DIGIT 3.0 service on unified-dev / unified-qa** (self-service):

1. `deploy-as-code/helm/charts/kargo/config/projects/<project>.yaml`, under `kargo.services`, copy a
   sibling entry:
   ```yaml
       - name: my-service
         chart: my-service
         dbMigration: true
         freightCreationPolicy: Manual
         imageSelectionStrategy: NewestBuild
         cacheByTag: true
         discoveryLimit: 20
         interval: 5m0s
   ```
2. `deploy-as-code/helm/environments/digit-3.0/<module>.yaml`, add the service block, copying a
   sibling's structure (your own app settings are free):
   ```yaml
   my-service:
     replicas: 1
     ingress:
       enabled: true
       zuul: true
     initContainers:
       dbMigration:
         enabled: true
   ```
3. Same file, `cluster-configs.configmaps.egov-service-host.data`:
   `my-service: http://my-service.<namespace>:8080/`
4. After merge, promote the first Freight in Kargo. The Argo CD Application appears after that
   promotion (kargo-managed ApplicationSets).

**Onboard on uat-saas / digit-lts (published charts)**: add `- name: my-service` to the
ApplicationSet list (`deploy-as-code/helm/charts/argo-cd/egov/...`) and the service block with its
`chart-version` to the env file.

**Onboard on unified-sandbox**: add the entry under `deployment.apps` using a
project/namespace/chartRepo combination another app already uses (`core`/`egov`,
`lpms`/…), the service block with its `chart-version`, and the service under its Kargo project in
`kargo/unified-sandbox.yaml`. Backbone and security projects are DevOps-only.

**Change an image tag**: if Kargo promotes the service, promote in Kargo:
```sh
kargo get freight --project <project> --stage <service>-<env>
kargo promote     --project <project> --stage <service>-<env> --freight <id>
```
or use the Kargo UI. Hand edits are only self-service for services Kargo does not manage.

**Give a service more memory**: change `memory_limits` (and `memory_requests`) by up to 512Mi per
PR, per replica count. Need more? Open the PR anyway: it goes to DevOps review with the numbers
already in the comment, so the review is quick.

### Keep your PR self-service

- One service (or one onboarding) per PR; no unrelated edits.
- Never mix a secrets change into a self-service PR: it turns the whole PR into a DevOps review.
- Copy structure from a sibling service instead of inventing keys.
- Draft PRs are not checked; mark ready when done.

---

## For DevOps

### How it works

```
PR opened/updated ──► env-guard workflow (pull_request_target, always the copy on master)
                        │ guard code + policy: checked out from unified-dev (env-guard) / master (chart-guard)
                        │ PR head: fetched as git data only, parsed with yaml.SafeLoader, never executed
                        ▼
                     guard.py: per-file handler → findings (auto | devops | fail) → strictest wins
                        ▼
      comment + label + commit status `env-guard` on the PR head (required by the ruleset)
                        ▼
      enforce mode & verdict auto ──► env-guard App approves, `gh pr merge --squash --auto --match-head-commit`
      verdict changes on a later push ──► queued auto-merge is cancelled
```

| File | What |
|---|---|
| `.github/env-guard/guard.py` | Engine (DIGIT-DevOps). Handlers: `env_values`, `kargo_project`, `kargo_pipelines`, `appset_list`, `secrets`, `devops`. |
| `.github/env-guard/policy.yaml` | Per-branch rules, limits, protected services, sensitive keys, mode. **Single copy on unified-dev**, read by all five branches. |
| `.github/env-guard/test_guard.py`, `backtest.py` | 36 unit tests; replay of merged PRs. |
| `.github/env-guard/rulesets/env-guard.json` | Ruleset that requires the `env-guard` status (Kargo + admins bypass, like the image.tag guards). |
| `.github/workflows/env-guard.yml` **on master** | One workflow for all five branches. GitHub always runs a `pull_request_target` workflow from the default branch, so a copy on an env branch would never fire. |
| helm-charts `.github/chart-guard/`, `.github/workflows/chart-guard.yaml` | Same design for charts. |

**Security model.** `pull_request_target` runs the workflow file from master (the default branch), so a PR
cannot change the workflow or the rules that judge it; `.github/**` is never self-service. The
PR's files are read with `git show` and parsed with the safe loader; no script, chart, plugin or
hook from the PR runs. Actions are pinned to commit SHAs. The bot token is a dedicated GitHub App
(approve + merge only), never a person's token. Merges are pinned to the evaluated head commit.

### What the history says

Replaying every merged PR with the current policy (merged PRs since 2026-11-17):

| Branch | PRs by developers | ✅ auto | ↪ Kargo redirect | 👀 DevOps |
|---|---|---|---|---|
| unified-dev | 56 | 23 | 5 | 28 |
| unified-qa | 7 | 3 | 0 | 4 |
| uat-saas | 3 | 0 | 0 | 3 |
| digit-lts | 32 | 9 | 12 | 11 |
| unified-sandbox | 11 | 1 | 0 | 10 |
| **DIGIT-DevOps** | **109** | **36** | **17** | **56** |
| helm-charts | 49 | 27 | — | 22 |

About half of developer PRs need no DevOps time. Those still routed to DevOps are the ones that
should be: Kong routes, Keycloak/OTP, CSP, DB SSL, filestore credentials, Postgres settings,
`cluster-configs`, analytics/backbone onboarding, resource jumps (e.g. +700m CPU). On
unified-sandbox, 6 of the 10 are plain config values held only because the branch is strict;
`config_changes: auto` there would make them self-service.

Re-run it any time:
```sh
gh pr list --repo egovernments/DIGIT-DevOps --base unified-dev --state merged --limit 3000 \
  --json number,title,author,mergedAt,mergeCommit > prs.json
python3 .github/env-guard/backtest.py --branch unified-dev --prs prs.json --csv out.csv
```

### Rollout (this week)

| When | Step | Who |
|---|---|---|
| Thu 17 – Fri 18 Dec | Merge the guard code on unified-dev (#6355), the workflow on master (#6362) and helm-charts #334 (report mode). Confirm the first live comment; if no run appears, an org owner must allow `pull_request_target` in the Actions event policy (blocked by default in public repos since 2 Dec 2026). | DevOps |
| Fri 18 Dec | Close the gaps below (token, CODEOWNERS, digit-lts code-owner review). Create the App. | Repo admin |
| Fri 18 – Tue 22 Dec | Watch report-mode verdicts on live PRs. Anything marked ✅ that you would not have merged → tighten `policy.yaml`, add a test. | DevOps |
| Tue 22 Dec | Apply the rulesets/protection below. `mode: enforce` for **unified-dev, unified-qa, helm-charts**. | DevOps + admin |
| Wed 23 Dec | `mode: enforce` for **digit-lts, uat-saas, unified-sandbox**. Announce in the dev channels with a link to this page. | DevOps |
| Week 2 | Move this doc and `.github/env-guard` to `master` (`GUARD_REF: master`); post-merge health check + auto-revert; render check; namespace quotas. | DevOps |

### Close these gaps first

1. **Revoke `CODEOWNER_APPROVAL_TOKEN`.** The old `auto-merge-tag-bumps.yml` (removed by this change
   on unified-dev and unified-qa) used a code owner's personal token under `pull_request`, which runs
   the PR's *own* copy of the workflow: anyone with write access could edit it in a PR and use the
   token. It also never ran (`branches: [unified-env-lts]`). Delete the secret and revoke the token.
2. ~~uat-saas CODEOWNERS names no owners~~: fixed in #6368 (`* @egovernments/egov-devops` on all five branches).
3. **digit-lts** does not require code-owner review, and no branch dismisses stale approvals:
   `enforce-settings.sh` (below) turns both on, so a push after any approval needs a new one.

### Turn on enforce

1. **GitHub App** `digit-devops-workflows` (the existing DevOps workflows App) gets *Pull requests:
   read & write* on top of its permissions; an org owner accepts the new permission on the
   installation. It must be installed on DIGIT-DevOps and helm-charts. The workflows mint its token
   from the org secrets `BUILD_APP_CLIENT_ID` / `BUILD_APP_PRIVATE_KEY`.
   Note: that key is an org secret, so anyone who can run a workflow in a repo that reads it can mint
   a token that merges past review on the env branches. Keep the secret scoped to the fewest repos.
2. **Repository settings**, by a repo admin, with `.github/env-guard/enforce-settings.sh` (a dry run
   unless `--apply`; safe to re-run). For each branch in `BRANCHES` it lets the App merge without a
   human review and push past the restrictions (like `kargo-unified-dev`), dismisses stale
   approvals, requires code-owner review, and requires the `env-guard` status through the
   `env-guard required` ruleset (Kargo and repo admins bypass it). On helm-charts it allows
   auto-merge, lets the App merge to master and adds `chart-guard` to the master ruleset.
   ```sh
   # Mon 21 Dec
   BRANCHES="unified-dev unified-qa" .github/env-guard/enforce-settings.sh            # read the plan
   BRANCHES="unified-dev unified-qa" .github/env-guard/enforce-settings.sh --apply
   # Wed 23 Dec
   BRANCHES="uat-saas digit-lts unified-sandbox" HELM=no .github/env-guard/enforce-settings.sh --apply
   ```
   Open PRs get the required status at their next push or label change; until then DevOps merges
   them as before (admins bypass the ruleset).
3. Re-check the PRE-ENFORCE items: the Actions policies that allow `pull_request_target` for the
   guard workflows are still there (Settings → Actions), and a `*-secrets.yaml` PR comment shows key
   names only.
4. Set `mode: enforce` for the branch in `policy.yaml` (env-guard) or `.github/chart-guard/policy.yaml`
   (chart-guard). It takes effect for the next PR event once merged.

The bot caps self-service merges at 20 a day per branch (30 for helm-charts); beyond that it leaves
PRs for DevOps.

### Tune the policy

- Edit `.github/env-guard/policy.yaml` on unified-dev; add a test in `test_guard.py`; run
  `python3 -m pytest .github/env-guard -q` (CI runs it too) and the backtest to see the effect on
  real history before merging.
- Common dials: `config_changes` (auto/devops per branch), `onboarding`, `resources.max_increase`,
  `resources.ceiling`, `resources.new_service`, `replicas_max`, `protected_services`,
  `sensitive_key_pattern`, `kargo_hand_edit`, file rules per branch.
- A new env file or ApplicationSet folder is DevOps-only until a file rule names it.

### Off switch

- Per branch: set `mode: report` in the policy (bot stops approving/merging, keeps commenting).
- Everything: disable the workflow in the Actions tab, and remove `env-guard` from the ruleset.
- A DevOps owner can always review and merge any PR as today; a blocked PR takes the
  `env-guard/override` label.

### Known limits (week 2)

- No Helm render of the change yet: a values typo that is valid YAML but wrong for the chart still
  needs Argo CD to show it. Plan: render base vs head in an unprivileged job.
- No post-merge watch: plan a job that waits for the Argo CD Application to be Healthy after an
  auto-merge and opens a revert PR (and alerts) if it degrades.
- Cluster-side backstops are missing: no ResourceQuota/LimitRange in any namespace, and Kyverno runs
  in Audit mode only on unified-sandbox. Add quotas sized to today's usage plus headroom.
- Image existence in the registry is not checked (tags are often pushed after the PR).
