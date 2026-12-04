# DIGIT SaaS partner template

Everything a partner needs to deploy DIGIT SaaS (backbone, core, LPMS, …) to their own Kubernetes
cluster. Copy this folder into **your own Git repository**: it only says **what** to deploy. **How**
(the helmfiles, charts and product releases) comes from
[egovernments/helm-charts](https://github.com/egovernments/helm-charts) at the commit you pin.

Questions: **[FAQ.md](FAQ.md)**.

## What is in this folder

| File | What it is | Do you edit it? |
|---|---|---|
| `helmfile.yaml.gotmpl` | Entry point. Reads your environment files and loads the DIGIT helmfiles from helm-charts | **No**, never |
| `environments/example.yaml` | Example environment: what to deploy and every service's settings | Copy to `environments/<env>.yaml`, fill the `<...>` |
| `environments/example-secrets.yaml` | Example secrets: passwords and keys, same layout | Copy to `environments/<env>-secrets.yaml`, fill, encrypt |
| `.sops.yaml` | Which key encrypts the secrets files | Put your age public key in |
| `charts/hello-partner/` | Example of your own Helm chart | Optional: add your charts here |
| `helmfiles/example.yaml.gotmpl` | Example of your own helmfile | Optional |
| `.gitignore` | Keeps decrypted copies out of Git | No |

### The environment file in 30 seconds

```yaml
deployment:                         # WHAT to deploy and FROM WHERE (the only non-Helm section)
  helm-charts-ref: <commit SHA>     # version of the DIGIT deployment logic
  products:                         # DIGIT products and their release versions
    backbone: {version: 3.1.2}
    core:     {version: 3.1.1}
    lpms:     {version: 3.0.0, namespace: lpms}
  argocd: {enabled: false, ...}     # true = Argo CD deploys

global:                             # given to every DIGIT service
  domain: <your-domain>

cluster-configs: {...}              # then one block per service = that chart's values.yaml
kong: {...}
workflow:
  image: {tag: <tag>}
pgadmin:
  enabled: false                    # turn a service off
```

The secrets file has the same layout. Shared secrets live under `cluster-configs.secrets.<name>`.

An environment can also be **split** into a folder, `environments/<env>/10-core.yaml`,
`20-lpms.yaml`, …, merged in name order. See FAQ "Can I split the environment file?".

## Before you start

- A Kubernetes cluster, a PostgreSQL database, object storage (S3, or in-cluster SeaweedFS), and a DNS name.
- Tools: `kubectl`, [helm](https://helm.sh) 3 with the plugins `helm-diff` and `helm-secrets`,
  [helmfile](https://github.com/helmfile/helmfile) 1.x, [sops](https://github.com/getsops/sops),
  [age](https://github.com/FiloSottile/age).
- `kubectl` pointed at your cluster.

## Set up your repository (once)

1. Copy this folder to the root of your repository. You can use a sub-folder instead; see FAQ "Can
   the files live in a sub-folder?".
2. Create your environment, here called `prod`:
   ```bash
   cp environments/example.yaml         environments/prod.yaml
   cp environments/example-secrets.yaml environments/prod-secrets.yaml
   ```
3. Fill every `<...>` in `environments/prod.yaml`: domain, database host and name, e-mail, bucket.
4. Fill every `<...>` in `environments/prod-secrets.yaml`. Use `openssl rand -hex 16` for `<random>`.
   **`kc-db` must stay its own user (`keycloak`), never the database master user** (FAQ).
5. Encrypt the secrets:
   ```bash
   age-keygen -o ~/.config/sops/age/prod.txt        # prints "Public key: age1..."
   # put that public key into .sops.yaml
   export SOPS_AGE_KEY_FILE=~/.config/sops/age/prod.txt
   sops -e -i environments/prod-secrets.yaml
   ```
   Keep the key file in your password manager. Without it nobody can decrypt the secrets.
6. Check everything renders. Nothing is deployed:
   ```bash
   export DIGIT_ENV=prod
   helmfile list                 # every release, its version, installed true/false
   ```
7. Commit and push.

Then deploy in **one** of the two ways below.

## Deploy manually (helmfile)

You run the commands. Good for a first try and for clusters without Argo CD.

```bash
export DIGIT_ENV=prod SOPS_AGE_KEY_FILE=~/.config/sops/age/prod.txt
helmfile -l product=backbone apply     # ingress, cert-manager, kafka, valkey, OpenBao, ...
# point your DNS name at the load balancer:
kubectl -n backbone get svc ingress-nginx-controller -o jsonpath='{.status.loadBalancer.ingress[0].hostname}'
helmfile -l product=core apply
helmfile -l product=lpms apply
```

OpenBao (secrets engine) sets itself up during the backbone step. Save its keys afterwards:
```bash
kubectl -n openbao get secret openbao-init -o jsonpath='{.data.root-token}' | base64 -d; echo
kubectl -n openbao get secret openbao-init -o jsonpath='{.data.unseal-key}' | base64 -d; echo
```

**Later changes:** edit the files, then `helmfile diff` to see the changes and `helmfile apply` to
apply them. Add `-l name=<service>` to touch one service only.

## Deploy with Argo CD (recommended for production)

Argo CD runs the same helmfile from your Git repository. From then on every change is a Git commit.

1. In `environments/prod.yaml`, set `deployment.argocd.enabled: true`, `repoURL` (your repo),
   `revision` (branch) and `path` (`.` if the files are at the repo root).
2. **Private repo:** give Argo CD read access through the `argo-cd` block in the secrets file. A GitHub
   App is recommended; see FAQ "Which GitHub credentials?". Commit and push.
3. Install Argo CD, once:
   ```bash
   export DIGIT_ENV=prod SOPS_AGE_KEY_FILE=~/.config/sops/age/prod.txt
   helmfile -l product=argocd apply
   ```
   This installs Argo CD, stores your age key in the cluster (Secret `argocd/sops-age`, never in Git)
   and creates the root application `digit`.
4. Watch it deploy everything, wave by wave (backbone → core → lpms → Argo CD itself):
   ```bash
   kubectl -n argocd get applications -w
   kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath='{.data.password}' | base64 -d; echo
   ```
5. Point DNS at the load balancer and save the OpenBao keys, as in the manual way.

**Later changes:** edit, commit, push. Argo CD picks it up within 3 minutes and changes only the
services whose settings changed. Don't run `helmfile apply` against an Argo CD cluster; the one
exception is `helmfile -l product=argocd apply` to change Argo CD itself.

## Everyday changes

| I want to | Change |
|---|---|
| change a service's setting or image | its block: `workflow: {image: {tag: <tag>}}` |
| turn a service off | `pgadmin: {enabled: false}` |
| use another chart version for one service | `workflow: {chart-version: 3.1.7}` |
| upgrade a whole product | `deployment.products.core.version` |
| use newer DIGIT deployment logic | `deployment.helm-charts-ref` |
| add my own service (chart in this repo) | `charts/<name>/` + `deployment.services.<name>: {chart: ./charts/<name>}` + a `<name>:` block |
| add a packaged chart | `deployment.repositories` + `deployment.services.<name>: {chart: <repo>/<chart>, version: <v>}` |
| replace a DIGIT chart with mine | `deployment.products.<p>.charts.<chart>: {chart: ./charts/<x>}` (and adjust its block) |
| add another product | `deployment.products.<p>: {version: <v>, namespace: <ns>}` |
| change a password | the secrets file (`sops environments/prod-secrets.yaml`), then restart the services using it |

Full reference of every option: helm-charts `helmfile/digit3-saas/README.md` and the example files' comments.
