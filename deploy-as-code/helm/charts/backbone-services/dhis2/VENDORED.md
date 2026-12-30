# dhis2 chart

Wrapper (`Chart.yaml`, `values.yaml`) around the vendored DHIS2 SRE chart in
`charts/dhis2`, so it takes its values from the `dhis2:` block of
`environments/unified-<env>.yaml` (password: `dhis2:` block of
`unified-<env>-secrets.yaml`), like the posthog wrapper.

## Vendored chart: DHIS2 SRE `dhis2` 1.5.0

Source: https://github.com/dhis2-sre/dhis2-core-helm, release `dhis2-1.5.0`
(published 2026-11-04). This is the DHIS2 SRE team's chart; DHIS2 does not publish
an officially supported one. hcm-demo-v2 runs an older copy of the same chart
(health-campaign-devops, `config-as-code/helm/charts/backbone-services/dhis2`).

Unpacked from `dhis2-1.5.0.tgz`
(sha256 `ea05febec3a28f776fb95c6e40e12cd16d3c78d646c6c8127cf5c3f288e6ce4b`).

## Local changes (re-apply on upgrade)

1. `templates/configmap.yaml`: `server.base.url` uses `ingress.path | trimSuffix "/"`.
   Upstream renders `https://<host>/`; DHIS2 warns that a trailing slash breaks
   password recovery, OIDC redirects and links in emails. Same fix as
   health-campaign-devops (`fix(dhis2): server.base.url without trailing slash`).
2. The bundled `minio` (Bitnami) and `doris` subcharts, their `dependencies` entries in
   `Chart.yaml`, `Chart.lock` and `README.md.gotmpl` are removed. Both subcharts are
   disabled here (filesystem storage, PostgreSQL analytics). If file storage ever moves
   to S3, point `storage`/`minIO` at the MinIO from egovernments/helm-charts instead.

Everything else (templates, values.yaml, config/, scripts/) is upstream as released.

## Upgrade

    gh release download dhis2-<ver> --repo dhis2-sre/dhis2-core-helm --pattern '*.tgz'
    tar xzf dhis2-<ver>.tgz   # replace charts/dhis2 with the new dhis2/ directory
    # re-apply the local changes above, bump the dependency version in Chart.yaml,
    # then `helm template` with values.yaml + environments/unified-<env>.yaml
