# Runbook: unified-dev

Read by the agent before every investigation.

## The stack

- Kubernetes (AWS EKS or Azure AKS). DIGIT services run in the namespaces egov, health, studio, urban, care, sdip and the
  DIGIT 3.0 namespaces (core-3-0, hcm-3-0, studio-3-0, utilities-3-0, lpms-3-0).
- Loki stream labels (promtail): `app` (the service, for example egov-user), `namespace`, `pod`, `container`.
- Prometheus is kube-prometheus-stack. The service of a scrape target is in the `job` label.
- Traces are in Jaeger. Services on tracer 2.9 send OpenTelemetry spans. Older services send spans with the Jaeger
  client. A trace does not continue across these two groups.
- Backbone: Kafka (kafka-kraft), Redis and Elasticsearch in the `backbone` namespace. Postgres is a managed
  PostgreSQL outside the cluster (Amazon RDS on EKS, Azure Database for PostgreSQL on AKS). Their metrics are not in
  Prometheus.
- Argo CD deploys everything from the `unified-dev` branch of egovernments/DIGIT-DevOps. A change made with kubectl
  is reverted by Argo CD.

## Rules for every analysis

- Every claim must be traced to a log line, a metric value, a trace or a file you read. Quote it.
- End with one verdict: CONFIRMED, LIKELY or INCONCLUSIVE.
- Never recommend deleting volumes, indices or data. Say "needs a person" instead.
