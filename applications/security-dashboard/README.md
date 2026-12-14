# security-dashboard

Centralized vulnerability dashboard for Trivy scan results across all GitHub
organizations and repositories. A Django service that ingests Trivy reports via
a POST API, stores them in a database, and renders a nested
**Organization → Repository → Service → Vulnerability** view.

Served under `/dashboard` (image `egovio/security-dashboard`).

## Hierarchy

```
Organization (GitHub org)
  └─ Repository            status: not onboarded | in progress | scanning live
       └─ Service          per-service Critical/High/Medium/Low counts
            └─ Finding      one Trivy vulnerability (code or image scan)
```

## Run locally

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
ESTATE_REPOS="health-campaign-services,DIGIT-Core,DIGIT-Studio" \
  python manage.py sync_estate                                   # seed the curated repo list
python manage.py import_ghpages egovernments/health-campaign-services   # real scan data (needs gh)
python manage.py runserver 8000
# open http://localhost:8000/dashboard/
```

SQLite by default. Set `POSTGRES_HOST` (+ `POSTGRES_DB/USER/PASSWORD`) for Postgres.

## Estate (which repos appear)

The home shows **only the repos you list** — a curated list, no org-wide crawl.
Edit it in the Helm **configmap** (`config.estate.repos`) as a plain list of repo
names, `org/name`, or GitHub URLs:

```yaml
config:
  estate:
    defaultOrg: egovernments     # org for bare names
    repos:
      - health-campaign-services
      - DIGIT-Core
      - DIGIT-Studio
      - digitnxt/digit3                                 # or org/name
      - https://github.com/egovernments/core-services   # or a URL
```

`sync_estate` upserts each as *Not onboarded* until a scan arrives (a live repo is
never downgraded) and, by default, **prunes** repos no longer in the list (keeping
any that have scans), so the home matches the list exactly. No GitHub token is
needed for a curated list. `config.estate.syncOnStart: true` runs it on container
start; run `python manage.py sync_estate` any time to re-apply (`--no-prune` to
keep extras).

| Env | Meaning |
|-----|---------|
| `ESTATE_REPOS` | the curated list: repo name / `org/name` / URL, comma-separated |
| `ESTATE_DEFAULT_ORG` | org applied to bare names (default `egovernments`) |
| `ESTATE_EXCLUDE` | `org/name` or bare names to skip |
| `ESTATE_ORGS` *(optional)* | also pull EVERY repo of these orgs (needs `GITHUB_TOKEN`) |

## Ingest API

`POST /dashboard/api/v1/ingest/` (JSON):

```json
{
  "organization": "egovernments",
  "repository": "health-campaign-services",
  "service": "egov-hrms",
  "kind": "image",
  "branch": "develop",
  "pipeline": "reusable-build engine",
  "report": { "Results": [ { "Target": "...", "Vulnerabilities": [ ... ] } ] }
}
```

`report` accepts native Trivy JSON **or** `{"findings":[{"id","pkg","installed","fixed","severity","title","url"}]}`.
Re-posting the same `(service, kind)` replaces that scan's findings (idempotent).

`POST /dashboard/api/v1/onboard/` registers a repo (pipeline/status) without a scan.

Set `INGEST_TOKEN` to require `Authorization: Bearer <token>` on both endpoints.

## Config (env)

Everything is configurable via environment variables — nothing host/repo/credential
specific is hard-coded.

| var | default | purpose |
|-----|---------|---------|
| `URL_PREFIX` | `dashboard` | base context-path the app is served under |
| `PUBLIC_HOST` | *(empty)* | public domain; auto-added to ALLOWED_HOSTS + CSRF |
| `DJANGO_ALLOWED_HOSTS` | `*` | comma-separated hosts |
| `DJANGO_CSRF_TRUSTED` | *(empty)* | comma-separated `scheme://host` origins |
| `DJANGO_SECRET_KEY` | dev key | **set in production** |
| `DJANGO_DEBUG` | `1` | set `0` in production |
| `INGEST_TOKEN` | *(empty)* | bearer token required on the ingest API when set |
| `LOG_LEVEL` | `INFO` | root log level |
| `GUNICORN_WORKERS` / `GUNICORN_TIMEOUT` | `3` / `60` | server tuning |
| `SESSION_COOKIE_SECURE` / `CSRF_COOKIE_SECURE` | `0` | set `1` behind TLS |
| `USE_X_FORWARDED_HOST` / `SECURE_PROXY_SSL_HEADER` | `1` | trust ingress headers |
| `RUN_MIGRATIONS` | `1` | run `migrate` on container start |
| `POSTGRES_HOST` | *(unset)* | switch from SQLite to Postgres |
| `POSTGRES_PORT/DB/USER/PASSWORD` | 5432 / securitydashboard / … | DB connection |
| `POSTGRES_SSLMODE` | `prefer` | `require` for managed PG |
| `SQLITE_PATH` | `data/db.sqlite3` | SQLite file when no Postgres |

## Deploy (Helm)

Chart at `helm/security-dashboard`. Host, domain, context-path, image and creds are
all overridable; creds come from a chart-created Secret or an `existingSecret`.

```bash
# quick, chart-managed secret + values
helm upgrade --install security-dashboard ./helm/security-dashboard \
  --set host=security.digit.org --set contextPath=dashboard \
  --set image.tag=<tag> \
  --set postgres.host=<pg-host> --set postgres.password=<pw> \
  --set secrets.secretKey=<key> --set secrets.ingestToken=<token>

# production: creds from an existing (SOPS-managed) secret, node placement, TLS
helm upgrade --install security-dashboard ./helm/security-dashboard \
  -f helm/security-dashboard/values-unified-dev.yaml --set image.tag=<tag>
```

Key values: `host`, `contextPath`, `image.repository/tag`, `ingress.*`, `postgres.*`
(`enabled`, `host`, `passwordSecret`), `secrets.*` (`existingSecret`, `secretKey`,
`ingestToken`), `nodeSelector`, `tolerations`, `resources`. See `values.yaml`.
