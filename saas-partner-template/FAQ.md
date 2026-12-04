# FAQ

- [General](#general)
- [Manual deployment (helmfile)](#manual-deployment-helmfile)
- [Argo CD deployment](#argo-cd-deployment)
- [Troubleshooting](#troubleshooting)

## General

**Which files do I edit?**
Only `environments/<env>.yaml`, `environments/<env>-secrets.yaml`, `.sops.yaml`, and your own `charts/`
and `helmfiles/`. Never `helmfile.yaml.gotmpl`.

**Where do the DIGIT helmfiles and charts come from?**
From [egovernments/helm-charts](https://github.com/egovernments/helm-charts) at
`deployment.helm-charts-ref`. Charts come from `https://helm.digit.org`. Nothing is copied into your repo.

**How do I upgrade DIGIT?**
- One product: change `deployment.products.<p>.version`.
- The deployment logic and the product releases it knows: change `helm-charts-ref` to a newer commit.

Pin full commit SHAs, never a branch.

**Can I keep several environments in one repo?**
Yes: `environments/dev.yaml`, `qa.yaml`, `prod.yaml`, each with its own `-secrets.yaml`. Choose one with
`DIGIT_ENV=<env>`. With Argo CD, each cluster is set up once with its own `DIGIT_ENV` and only reads
that environment.

**Can I split the environment file?**
Yes. Use a folder `environments/<env>/` with `10-backbone.yaml`, `20-core.yaml`, `99-overrides.yaml`, …
- **Order:** `environments/<env>.yaml` (optional) is read first, then the folder files in name order; a
  later file wins.
- **Secrets:** files whose name contains `secrets` are read last, encrypted or plain.
- **Other files:** non-YAML files (`README.md`, …) are ignored.
- **Anchors:** YAML anchors (`&x` / `*x`) only work inside one file.
- **`helm-charts-ref`:** keep it in `environments/<env>.yaml` or the first folder file.

**Can the files live in a sub-folder (e.g. `deploy/`)?**
Yes. Run helmfile from that folder, and with Argo CD set `deployment.argocd.path: deploy`.

**Do I need to encrypt the secrets file?**
- **Public repo:** yes, always.
- **Private repo:** an unencrypted file also works, but everyone with read access then sees every password.

The file is detected automatically: encrypted files are decrypted, plain files are read as they are.

**age or a cloud KMS?**
age works everywhere, including data centres and on-prem, and needs no cloud account. A cloud KMS
(AWS KMS, Azure Key Vault) also works: put it in `.sops.yaml`, and for Argo CD set
`deployment.argocd.sops.awsRoleArn` or `azureClientId` instead of `ageKeySecret`.

**How does OpenBao (secrets engine) get its keys?**
Its bootstrap Job initialises it on the first deploy, unseals it and registers the services' AppRole
(`vault-approle` in the secrets file). Copy Secret `openbao/openbao-init` to your password manager.
For production, prefer an auto-unseal key:
- **Cloud:** `openbao.seal` with your cloud KMS.
- **Data centre / on-prem without KMS:** `openbao.staticSeal` with a 32-character key in the secrets file.

## Manual deployment (helmfile)

**What is the order?**
`helmfile -l product=backbone apply`, then `-l product=core`, then `-l product=lpms`. A plain
`helmfile apply` runs them all in that order.

**Can I deploy or check a single service?**
- `helmfile -l name=<service> diff|apply`: one service. Its dependencies are not deployed with it; add
  `--include-needs` for that.
- `-l product=<p>`: one product.
- `-l name=a -l name=b`: several services.
- `helmfile -l name=<service> template`: shows the manifests without touching the cluster.

**How do I see what will change before applying?**
`helmfile diff`. To skip false "changes" of generated certificates, use
`helmfile diff --diff-args '--dry-run=server'`.

**Every apply makes a new revision of elasticsearch-master. Is it recreating the certificates?**
No. A plain diff can't see the existing certificate, so it reports a change. The upgrade then keeps the
same certificate. After the first install, use `helmfile apply --diff-args '--dry-run=server'`.

**How do I remove a service?**
Set `<service>: {enabled: false}` and apply. Persistent volumes are kept; delete them yourself if you
want the space back.

## Argo CD deployment

**Do I still run helmfile?**
Only once, to install Argo CD: `helmfile -l product=argocd apply`. After that, push to Git. Argo CD runs
the same helmfile itself, one Application per service.

**How fast are changes applied?**
- **Default:** within 3 minutes of the push.
- **Immediately:** `kubectl -n argocd annotate application digit argocd.argoproj.io/refresh=hard --overwrite`,
  or add a GitHub webhook to `https://<your-domain>/argocd/api/webhook`.

**If I change one service, is everything redeployed?**
No. Only that service's Application syncs, and only its changed resources are updated.

Exceptions:
- `global:` changes go to every DIGIT service.
- Shared config in `cluster-configs` is updated in place, but services only read it at start-up: restart
  them.

**Which changes does Argo CD not pick up by itself?**
- The `deployment.argocd` settings `repoURL`, `revision`, `path`: re-run `helmfile -l product=argocd apply`.
- A new age key: re-run the same command with the new `SOPS_AGE_KEY_FILE`.
- Commits to other branches.

**Which GitHub credentials should Argo CD use for a private repo?**
Not a personal token.
- **GitHub App** (recommended): org Settings → Developer settings → GitHub Apps → New.
  - Homepage URL: your repo URL. Callback URL: empty. Webhook: off.
  - Permissions: Contents **Read-only** (Metadata is added automatically).
  - Install it on **Only select repositories** → your repo.
  - Put the App ID, the Installation ID (the number at the end of the installation's settings page URL)
    and the private key into the `argo-cd` block of the secrets file.
- **Deploy key**: `ssh-keygen -t ed25519`. Add the public key to the repo's Settings → Deploy keys (read
  only). Put the private key in the secrets file as `sshPrivateKey`, and use the `git@github.com:...`
  URL in both the secrets file and `deployment.argocd.repoURL`.

**Where exactly does the `argo-cd` block go?**
At the top level of the secrets file, **next to** `cluster-configs:`, not inside it:
```yaml
argo-cd:
  configs:
    repositories:
      deploy-repo:            # inside "repositories:"
        url: "https://github.com/<org>/<repo>.git"
        githubAppID: "..."
```

**Argo CD shows `authentication required: Repository not found`.**
Argo CD has no working credentials for your repo. Check:
- the `argo-cd` block's placement (above);
- `kubectl -n argocd get secrets -l argocd.argoproj.io/secret-type=repository` shows one Secret;
- the GitHub App is installed on the repo.

**Nothing deploys and `digit` waits on one Application.**
The root app deploys in waves and waits for each wave to be healthy. Find the Application that isn't
Healthy (`kubectl -n argocd get applications`) and look at its events in the Argo CD UI.

## Troubleshooting

**Keycloak is stuck in `Init:CrashLoopBackOff` with `password authentication failed`.**
`kc-db` in the secrets file was set to the database master user. Keycloak's setup then changed the
master password.
1. Set `kc-db` to its own user (`keycloak`, random password) and apply cluster-configs.
2. Reset the master password back to the one in `db`.
3. Delete the keycloak pod.

**A service waits for a Secret, e.g. `vault-approle` not found.**
The secrets file is missing it, or you filled `example-secrets.yaml` instead of `<env>-secrets.yaml`.
Only `<env>-secrets.yaml` (or folder files named `*secrets*`) is read.

**Certificates are not issued (HTTPS fails).**
Your DNS name must point at the ingress-nginx load balancer first. Check with
`kubectl get certificate,challenge -A`.

**otp, individual, employee-onboarding or vc crash with a Vault error.**
OpenBao isn't set up yet, or `vault-approle` is missing from the secrets file. Check
`kubectl -n openbao logs job/openbao-bootstrap --all-containers` for `ready`, then restart those services.

**A database migration fails: `relation ... does not exist`.**
Look at the migration log: `kubectl -n <ns> logs <pod> -c db-migration`. Fix the cause, then run the
apply (or the Argo CD sync) again.

**I swapped a DIGIT chart for my own and it pulls a wrong image.**
The service's block (for example `image.tag`) still applies to your chart. Adjust that block.

**`helmfile` says `no environment files`.**
`DIGIT_ENV` doesn't match a file: you need `environments/<env>.yaml` or a folder `environments/<env>/`.
