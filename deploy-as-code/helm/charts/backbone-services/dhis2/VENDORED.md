# Vendored chart: DHIS2 SRE `dhis2` 1.5.0

Source: https://github.com/dhis2-sre/dhis2-core-helm, release `dhis2-1.5.0`
(published 2026-11-04). This is the DHIS2 SRE team's chart; DHIS2 does not publish
an officially supported one. hcm-demo-v2 runs an older copy of the same chart
(health-campaign-devops, `config-as-code/helm/charts/backbone-services/dhis2`).

Unpacked from `dhis2-1.5.0.tgz`
(sha256 `ea05febec3a28f776fb95c6e40e12cd16d3c78d646c6c8127cf5c3f288e6ce4b`),
including its packaged `minio` and `doris` subcharts (both disabled here).

## Local changes (re-apply on upgrade)

1. `templates/configmap.yaml`: `server.base.url` uses `ingress.path | trimSuffix "/"`.
   Upstream renders `https://<host>/`; DHIS2 warns that a trailing slash breaks
   password recovery, OIDC redirects and links in emails. Same fix as
   health-campaign-devops (`fix(dhis2): server.base.url without trailing slash`).

2. The subcharts' `README.md` files (`charts/minio`, `charts/minio/charts/common`,
   `charts/doris`) are removed: documentation only, and minio's contains an example
   `BEGIN RSA PRIVATE KEY` block that the repo's secret scanner (env-guard) blocks.

Nothing else differs from upstream: values for this environment live in
`environments/unified-dhis2-dev.yaml` (+ `-secrets.yaml`).

## Upgrade

    gh release download dhis2-<ver> --repo dhis2-sre/dhis2-core-helm --pattern '*.tgz'
    tar xzf dhis2-<ver>.tgz   # replace this directory's contents, keep this file
    # re-apply the local changes above, then `helm template` with the env values
