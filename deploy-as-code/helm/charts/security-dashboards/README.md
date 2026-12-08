# Security dashboards (unified-dev)

DefectDojo + Deepfence ThreatMapper, deployed by Argo CD into the **`security`**
namespace on unified-dev. Both are registered through the unified-dev app-of-apps,
so a merge to `unified-dev` is enough -- no manual `kubectl apply`.

| App | Role | Fed by |
|-----|------|--------|
| DefectDojo | CI / SBOM findings triage | Trivy JSON via `POST /api/v2/import-scan/` (engine wiring, next PR) |
| ThreatMapper console | registry / SBOM scanning + threat graph | console API (sensor disabled) |

Manifests:
- `argo-cd/unified-dev/security/security-dashboards-app-project.yaml` -- AppProject, confined to the `security` namespace.
- `argo-cd/unified-dev/security/security-dashboards-applications.yaml` -- the two Applications.
- `environments/security-defectdojo.yaml` and `environments/security-threatmapper.yaml` -- the Helm values, in the `environments/` dir per convention. **One file per chart, not one shared file:** DefectDojo's chart hard-fails (`{{ fail }}`) if a top-level `redis:` key is present, and ThreatMapper's chart requires one -- verified with `helm template`. `environments/security-secrets.yaml` is the SOPS companion (not yet committed -- see Prerequisites).

## Routing

Single domain **`security.digit.org`**, path-based (nginx, cert `letsencrypt-prod`):

| Path | App | How |
|------|-----|-----|
| `security.digit.org/defectdojo` | DefectDojo | `django.ingress.path=/defectdojo` + `DD_URL_PREFIX=defectdojo` (app is base-path aware) |
| `security.digit.org/` | ThreatMapper console | its chart **hardcodes** the ingress path to `/`, and the UI is not base-path aware, so it takes the host root |

The TLS cert for the host is issued once (cert-manager annotation on the DefectDojo ingress, secret `security-digit-org-tls`); the ThreatMapper ingress reuses that secret.

## Footprint

Both run on the dedicated `securitypool` node (`Standard_D4as_v5`, taint
`dedicated=security:NoSchedule`). Shared infra is reused, so **no in-cluster
Kafka/Postgres/Redis** are created:

- **Kafka** -> backbone (`kafka-kraft.backbone:9092`)
- **Postgres** -> Azure Flexible Server `unified-dev-server.postgres.database.azure.com`
- **Redis** -> backbone (`redis.backbone:6379`)
- **neo4j** stays in-cluster (no managed equivalent), capped so a scan burst can't OOM the node
- **MinIO** stays in-cluster (tiny)

## Prerequisites (do before / at first sync)

The Applications stay `Degraded` until these exist. None are committed to git.

### 1. Databases on the Azure Flexible PG server
Create two databases + owners on `unified-dev-server`:
- `defectdojo` (owner `defectdojo`)
- `deepfence`  (owner `deepfence`)

### 2. Secrets in the `security` namespace (via SOPS / Azure Key Vault)

| Secret | Keys | Holds |
|--------|------|-------|
| `defectdojo-postgresql-specific` | `postgresql-password` | DefectDojo DB user password |
| `deepfence-postgres-external` | per chart `postgres` secret | Azure Flex PG host/user/password/db for ThreatMapper |
| `deepfence-kafka-external` | `DEEPFENCE_KAFKA_BROKERS` | `kafka-kraft.backbone:9092` |
| `deepfence-redis-external` | per chart `redis` secret | backbone Redis host/port (+ password if any) |
| neo4j auth | `neo4j.secrets.NEO4J_AUTH` (`neo4j/<password>`) | supplied as a **SOPS-encrypted values overlay** added to the ThreatMapper Application's `valueFiles`; not committed here |

> Confirm whether backbone Redis requires auth; if so add `DD_CELERY_BROKER_PASSWORD`
> via `extraSecrets` in `environments/security-defectdojo.yaml` and the
> `deepfence-redis-external` secret.

## Scope notes

- **ThreatMapper sensor is disabled** (`console_agents.enabled: false`) so the
  runtime scanner (cluster DaemonSet + agent ClusterRole) is NOT created -- the
  console does registry/SBOM/API scans, not live node scanning.
- **Two unavoidable cluster-scoped objects (ThreatMapper):** the console chart
  renders a read-only `ClusterRole` + `ClusterRoleBinding` (`pods`, `pods/log`:
  get/list/watch) with **no values toggle** (verified with `helm template`). They
  are the only objects outside the `security` namespace; the AppProject allows
  `ClusterRole`/`ClusterRoleBinding` for the ThreatMapper Application to sync.
- **Ingress is open (no auth yet).** Both are reachable on `security.digit.org`
  (see Routing). Authentication (Dex-GitHub + oauth2-proxy in front of the ingress)
  is a follow-up PR -- until then rely on DefectDojo's own login and ThreatMapper's
  console login, and keep DNS off public resolvers if the env isn't meant to be open.
- **Nightly stop/start:** the unified-dev scheduler stops the whole cluster outside
  working hours, so these dashboards are up only in that window.
