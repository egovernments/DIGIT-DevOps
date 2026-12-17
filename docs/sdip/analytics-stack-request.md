# SDIP analytics stack on unified-dev: request to DevOps

SDIP is adding a query builder and AI analytics. This PR adds Helm charts only.
It does **not** add them to the SDIP ApplicationSet, so nothing deploys on merge.

All data on DEV is synthetic. No real citizen data.

## Charts in this PR (`charts/sdip-services/`)

| Chart | What | Image | Storage | Memory |
|---|---|---|---|---|
| `sdip-trino` | Federated query engine, one node, internal only (`sdip-trino.sdip:8080`) | `trinodb/trino:484` | none | 2-3 Gi |
| `sdip-lenspack` | AI analytics boards and chat, shown in the SDIP UI | **not published yet** (built from `Phase-2/lenspack/Dockerfile` in egovernments/SDIP) | 2 Gi | 0.25-1 Gi |
| `sdip-mssql` | Mock department database (SQL Server 2022 Developer) | `mcr.microsoft.com/mssql/server:2022-latest` | 10 Gi | 2-2.5 Gi |
| `sdip-oracle` | Mock department database (Oracle Free 23) | `gvenzl/oracle-free:23-slim-faststart` | 10 Gi | 2-2.5 Gi |

The charts follow the `sdip-backend` pattern: `values.yaml`, overridable by a
`<chart-name>:` block in `environments/unified-sdip-dev.yaml`. They were not
rendered with `helm template` yet (no Helm on the author's machine); please lint.

## What we need from DevOps

1. **ClickHouse.** May SDIP use the existing `clickhouse` namespace instance
   (ClickStack, 25.7)? If yes: run `docs/sdip/clickhouse-accounts.sql`
   (database `sdip`, users `sdip_rw`, `sdip_read`, `sdip_nl_sql`). If it
   is reserved for logs, please advise on a separate ClickHouse for SDIP.
2. **PostgreSQL.** Database `sdip_analytics` on `backbone-3-0` PostgreSQL 18
   (in-cluster, so SDIP can port-forward to load data): run
   `docs/sdip/postgres-accounts.sql`.
3. **Secrets** (SOPS, namespace `sdip`), keys only; values to be agreed privately:
   - `sdip-trino-catalogs`: `SDIP_PG_URL`, `SDIP_PG_USER`, `SDIP_PG_PASSWORD`,
     `CLICKHOUSE_URL`, `CLICKHOUSE_USER`, `CLICKHOUSE_PASSWORD`; later, when the
     `sqlserver`/`oracle` catalogs are switched on (`enabledCatalogs`),
     `MSSQL_USER`, `MSSQL_PASSWORD`, `ORACLE_APP_USER`, `ORACLE_APP_USER_PASSWORD`.
     Read-only users only, never `sa`/`SYSTEM`.
   - `sdip-lenspack`: `ANALYTICS_DB_URL`, `LENSPACK_ADMIN_PASSWORD`
   - `sdip-mssql`: `MSSQL_SA_PASSWORD`, `MSSQL_LOADER_PASSWORD`, `MSSQL_READER_PASSWORD`
   - `sdip-oracle`: `ORACLE_PASSWORD`, `APP_USER_PASSWORD`, `ORACLE_READER_PASSWORD`
4. **Lenspack image.** An image build for `Phase-2/lenspack` (like
   `sdip-backend`/`sdip-ui` in `build/build-config.yml`), e.g. `egovio/sdip-lenspack`.
5. **Lenspack web address.** The UI shows it in a frame, so the browser must
   reach it on the SDIP host itself over https (e.g. `sdip.unified-dev.digit.org/lenspack`):
   its sign-in page cannot be framed and its cookie is Secure + SameSite=Strict, so
   users sign in once in a new tab. Ingress is off in the chart until this is agreed.
6. **Scheduling dbt.** Can SDIP's dbt models run on the existing Airflow?
7. **Deploy.** When 1-5 are in place, add `sdip-trino`, `sdip-mssql`,
   `sdip-oracle` and later `sdip-lenspack` to
   `charts/argo-cd/unified-dev/sdip/sdip-app-set.yaml`.

## Built in

- Accounts the charts create themselves (passwords from the Secrets):
  - SQL Server: database `sdip`, `sdip_loader` (read-write) and `sdip_reader`
    (read-only, for Trino), by a PostSync Job that is safe to re-run.
  - Oracle: `sdip` (read-write owner, made by the image) and `sdip_reader`
    (read-only on schema `sdip`), on first database creation.
- Ready-to-run scripts for the shared databases, to be run once by DevOps:
  `docs/sdip/clickhouse-accounts.sql` (sdip_rw, sdip_read, sdip_nl_sql) and
  `docs/sdip/postgres-accounts.sql` (sdip_analytics_rw, sdip_analytics_ro).
- SDIP developers load synthetic data from laptops through `kubectl port-forward`
  (read-only cluster role is enough), so the analytics PostgreSQL should be
  **in the cluster** (backbone-3-0 PostgreSQL 18): the Azure server cannot be
  port-forwarded.

- NetworkPolicies: Trino accepts only sdip-backend and sdip-lenspack; SQL Server and
  Oracle accept only Trino; Lenspack accepts only the nginx ingress controller
  (namespace `backbone`) and sdip-ui.
- SQL Server and Oracle have startup probes for the first database creation;
  Oracle is ready only when its own `healthcheck.sh` passes.

## Open on the SDIP side

- Trino still needs architecture sign-off (see the earlier SDIP CI/CD handover note).
- Lenspack has no Trino connector yet; it reads the analytics database directly.
- The AI chat sends query results to an external model; it stays off until the
  data owner approves.
- SQL Server Developer and Oracle Free are licensed for development and test only.
