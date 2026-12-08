# unified-sandbox

Everything for the unified-sandbox environment (AWS EKS, https://try.digit.org, prod mode) on one branch.

| Path | What |
|---|---|
| `infra-as-code/terraform/aws/` | Terraform: VPC, EKS, RDS, SOPS KMS key, Vault auto-unseal key, Argo CD (`README.md` there) |
| `environments/unified-sandbox.yaml` | Env file: `deployment.apps` (which Applications exist) + one block per service with its `chart-version` |
| `environments/unified-sandbox-secrets.yaml` | Secrets, SOPS-encrypted with the KMS key in `.sops.yaml` |
| `argocd/` | `bootstrap.yaml` (applied once by hand), AppProjects, the ApplicationSet that turns `deployment.apps` into Applications |
| `kargo/unified-sandbox.yaml` | Kargo pipelines on kargo.digit.org: chart-only Freight, stage `unified-sandbox` writes `<service>.chart-version` here |

## Everyday changes

**Change a service's settings:** edit its block in the env file, then commit. Argo CD syncs only that Application.

**Change a chart version:** promote it in Kargo, stage `unified-sandbox`. You can also edit `<service>.chart-version` yourself.

**Add a service:**
1. Add an entry under `deployment.apps`, with `project`, `namespace` and `chartRepo`.
2. Add a `<service>:` block with its `chart-version`.
3. To let Kargo manage its version, also add the service to `kargo/unified-sandbox.yaml`.

**Change a secret:** run `AWS_PROFILE=unified-sandbox sops environments/unified-sandbox-secrets.yaml`, then commit.

## First setup (done once)

1. `terraform apply` in `infra-as-code/terraform/aws`.
2. `kubectl apply -f argocd/bootstrap.yaml`.
3. Point `try.digit.org` at the ingress-nginx load balancer:
   ```bash
   kubectl -n backbone get svc ingress-nginx-controller
   ```
4. Initialise Vault. It unseals itself with KMS from then on:
   ```bash
   kubectl -n backbone exec vault-0 -- vault operator init -recovery-shares=1 -recovery-threshold=1
   ```
   Keep the output in the password manager.
