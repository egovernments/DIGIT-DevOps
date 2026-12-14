# Security dashboards (unified-dev)

Deepfence ThreatMapper console, deployed by Argo CD into the **`security`**
namespace on unified-dev. Registered through the unified-dev app-of-apps, so a
merge to `unified-dev` is enough -- no manual `kubectl apply`. The in-house
**security-dashboard** (centralized Trivy vulnerability dashboard) also lands in
this namespace via its own Kargo-managed chart; an **oauth2-proxy** gate fronts
the host.

| App | Role | Fed by |
|-----|------|--------|
| ThreatMapper console | registry / SBOM scanning + threat graph | console API (sensor disabled) |
| security-dashboard | centralized Trivy code + image findings | engine CI ingest + private blob store |

> DefectDojo was removed (unused); Trivy results flow to the security-dashboard
> ingest API + the private blob store, not to a triage aggregator.

Manifests:
- `argo-cd/unified-dev/security/security-dashboards-app-project.yaml` -- AppProject, confined to the `security` namespace.
- `argo-cd/unified-dev/security/security-dashboards-applications.yaml` -- the ThreatMapper + oauth2-proxy Applications.
- `charts/security/deepfence-console/` -- the **vendored** ThreatMapper chart (2.5.8, which has no upstream Helm repo, only a git path). The Application is **single-source** off this, which is what lets it resolve a relative `secrets://` valueFile for the neo4j auth -- ArgoCD does not expand the `$values` multi-source ref inside a `secrets://` argument.
- `environments/security/ThreatMapper.yaml` -- the Helm values, in the `environments/` dir per convention. SOPS companion `environments/security/ThreatMapper-secrets.yaml` holds the secret values (see Secrets below).

## Routing

Single domain **`security.digit.org`**, path-based (nginx, cert `letsencrypt-prod`):

| Path | App | How |
|------|-----|-----|
| `security.digit.org/` | ThreatMapper console | its chart **hardcodes** the ingress path to `/`, and the UI is not base-path aware, so it takes the host root |
| `security.digit.org/dashboard` | security-dashboard | `URL_PREFIX=dashboard` (app is base-path aware) |

The TLS cert for the host is issued once (cert-manager annotation on the **ThreatMapper ingress**, secret `security-digit-org-tls`); the other ingresses reuse that secret.

## Footprint

Runs on the dedicated `securitypool` node (`Standard_D4as_v5`, taint
`dedicated=security:NoSchedule`). Shared infra is reused, so **no in-cluster
Kafka/Postgres/Redis** are created:

- **Kafka** -> backbone (`kafka-kraft.backbone:9092`)
- **Postgres** -> Azure Flexible Server `unified-dev-server.postgres.database.azure.com`
- **Redis** -> backbone (`redis.backbone:6379`)
- **neo4j** stays in-cluster (no managed equivalent), capped so a scan burst can't OOM the node
- **MinIO** stays in-cluster (tiny)

## Secrets (committed, SOPS-encrypted via the unified-dev Azure Key Vault)

Secret values live in `environments/security/ThreatMapper-secrets.yaml`, encrypted
with the `unified-dev-sops-kv` Key Vault (`.sops.yaml` rule
`environments/security/.*-secrets.yaml`). Edit with
`sops environments/security/ThreatMapper-secrets.yaml` (needs Key Vault Crypto User).

The secrets file uses **plain keys** (`host`, `port`, `database`, `user`,
`password`, `sslmode`, `db`, `tls`, `brokers`), nested per app
(`cluster-configs.secrets.threatmapper.*`). The cluster-configs templates in
`templates/secrets/security/` map those to the exact `DEEPFENCE_*` env keys the
ThreatMapper chart requires, so the source stays readable.

Live k8s Secrets created in the `security` namespace:

| Secret | From (readable keys) | Rendered by |
|--------|----------------------|-------------|
| `threatmapper-postgres` | `threatmapper.postgres.{host,port,database,user,password,sslmode}` | **cluster-configs**, fed `ThreatMapper-secrets.yaml` |
| `threatmapper-kafka` | `threatmapper.kafka.brokers` | **cluster-configs** |
| `threatmapper-redis` | `threatmapper.redis.{host,port,db,tls}` | **cluster-configs** |
| neo4j auth | `neo4j.secrets.NEO4J_AUTH` | the **ThreatMapper Application** itself (neo4j is in-cluster `create:true`, so the chart builds its own neo4j secrets from this value; it would name-collide if cluster-configs made it). Injected as a `secrets://` values overlay. |

`ThreatMapper-secrets.yaml` is **dual-consumed**: cluster-configs reads its
`cluster-configs.secrets.*` block, the ThreatMapper Application reads its
`neo4j.secrets.*` block; each ignores the other's keys.

> The `secrets://` scheme is decrypted by argocd-repo-server. Because the
> ThreatMapper Application is **single-source** (vendored chart), the neo4j
> overlay path is resolved relative to the chart dir exactly like the
> cluster-configs apps -- no `$values` ref, which ArgoCD does not expand inside a
> `secrets://` argument.

## Prerequisites (do before / at first sync)

The Application stays `Degraded` until the database exists.

### Database on the Azure Flexible PG server `unified-dev-server`
Login role + database, created with the passwords from the live cluster-configs
secrets (admin `unifieddev`, creds from the `egov/db` secret, host from
`egov/egov-config`):
- `deepfence` (owner `deepfence`)

> Backbone Redis is assumed auth-less (the chart's redis secret carries no password).
> Confirm; if it needs auth, add the password to `threatmapper.redis` and the
> chart's expected key.

## Scope notes

- **ThreatMapper sensor is disabled** (`console_agents.enabled: false`) so the
  runtime scanner (cluster DaemonSet + agent ClusterRole) is NOT created -- the
  console does registry/SBOM/API scans, not live node scanning.
- **Two unavoidable cluster-scoped objects (ThreatMapper):** the console chart
  renders a read-only `ClusterRole` + `ClusterRoleBinding` (`pods`, `pods/log`:
  get/list/watch) with **no values toggle** (verified with `helm template`). They
  are the only objects outside the `security` namespace; the AppProject allows
  `ClusterRole`/`ClusterRoleBinding` for the ThreatMapper Application to sync.
- **Ingress auth:** the host is fronted by an oauth2-proxy gate
  (egovernments/egov-devops only). ThreatMapper's own console login still applies.
- **Nightly stop/start:** the unified-dev scheduler stops the whole cluster outside
  working hours, so these dashboards are up only in that window.
