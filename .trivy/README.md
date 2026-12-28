# Trivy scan policy (`.trivy/`)

This directory holds the Trivy scan configuration and the **accepted-risk exception
lists** used by the DIGIT-DevOps security scans and by the central reusable build
engine. Exceptions are kept here, in version control with per-entry justification
and an expiry, so that nothing is ever silently waived inside a workflow.

## Files

| File | Scope | Consumed by |
|---|---|---|
| `trivy.yaml` | Shared Trivy config (severities, scanners, rego data) | the scan workflows below |
| `.trivyignore.yaml` | Accepted-risk exceptions for **this repo's** Helm + registry scans | `trivy-helm-scan.yml`, `trivy-registry-scan.yml` |
| `terraform.trivyignore.yaml` | Accepted-risk exceptions for **this repo's** Terraform / IaC scan | `trivy-terraform-scan.yml` |
| `reusable-build.trivyignore.yaml` | Accepted-risk CVE exceptions for **consumer** service repos built through the reusable engine | `reusable-build.yaml` (the code + image gate) |

The first three scope DIGIT-DevOps itself. `reusable-build.trivyignore.yaml` is
different: it scopes the build gate that runs against the service repositories
(health-campaign-services, DIGIT-Works, Digit-Core, digit3, ...).

## How the reusable-build exceptions reach every consumer

`reusable-build.yaml` runs the gate as:
`trivy fs` (source) and `trivy image` (built app + db image), then a step that
**counts CRITICAL findings** in the JSON and fails the build if the count is above
zero. An ignored CVE is suppressed from that JSON, so it drops out of the count in
both the gate and the dashboard.

To keep one source of truth, the engine does **not** read a copy of this file from
each consumer repo. Instead it:

1. parses its own repo from `github.job_workflow_ref`,
2. sparse-checks-out `reusable-build.trivyignore.yaml` from that repo at
   `github.job_workflow_sha` (the exact commit the consumer pinned through the
   moving tag `reusable-build-v1`), and
3. passes it to every Trivy step via the `trivyignores` input.

So editing this one file and letting the moving tag advance applies the change to
**every** consumer on its next build. No consumer repo edit is needed.

## Policy for an exception

An entry is allowed only when **one** of these holds, with evidence:

- the finding is **not exploitable** in our code (e.g. the vulnerable code path is
  not used), or
- it is a **formally risk-accepted**, time-boxed interim exception while the real
  fix is planned.

Every entry MUST have:

- a specific `id` (one CVE per entry; never a blanket severity waiver),
- a `statement` saying why it is accepted, and
- an `expired_at` date, so the exception self-expires and is forced back for review.
  Once past that date Trivy stops suppressing the finding and the gate blocks again.

Scope an entry with `paths:` or `purls:` when it should apply only to certain
components. Prefer the narrowest scope that fixes the false block.

## Adding or removing an exception

1. Edit the right file (consumer-build exceptions go in
   `reusable-build.trivyignore.yaml`).
2. Fill `id`, `statement`, `expired_at`, and a comment block with the detail
   (scanner vs vendor severity, why it is not exploitable, the fix path, who
   raised and approved it, the review date).
3. Open a PR. CODEOWNERS review is the sign-off and the audit record.
4. To retire an exception, delete the entry (or let it expire). The gate then
   enforces the finding again on the next build.

## Current reusable-build exceptions

| CVE | Severity (scanner / vendor) | Why accepted | Added | Expires | Reference |
|---|---|---|---|---|---|
| CVE-2026-47884 | CRITICAL / MEDIUM | Spring `XsltView` SSRF/RCE; not exploitable (no XsltView in any repo); only Spring Boot 4 fixes it; interim acceptance pending that migration | 2026-12-04 | 2027-03-31 | eGov RFD thread "Handling CVE-2026-47884 across 60 Java microservices" |
| CVE-2026-47890 | CRITICAL / see advisory | Spring MVC SSE stream corruption with view fragments; not exploitable (no SSE / view rendering in the audited services); only Spring Boot 4 fixes it | 2026-12-28 | 2027-03-31 | Citizen-Complaint-Resolution-System #2908 |
| CVE-2026-59313 | CRITICAL / see advisory | Spring MVC functional-endpoint SSE stream corruption; not exploitable (no RouterFunction / SSE); only Spring Boot 4 fixes it | 2026-12-28 | 2027-03-31 | Citizen-Complaint-Resolution-System #2908 |
| CVE-2026-59414 | CRITICAL / see advisory | Spring Boot `EndpointRequest` / `PathRequest` trailing-slash bypass; not exploitable without Spring Security (not used by the audited services); no OSS 3.5 fix | 2026-12-28 | 2027-03-31 | Citizen-Complaint-Resolution-System #2908 |
| CVE-2026-111108 | CRITICAL / see advisory | Kafka broker OOM via array pre-allocation; services are clients of internal brokers; fix needs kafka-clients 4 (Spring Boot 4) | 2026-12-28 | 2027-03-31 | Citizen-Complaint-Resolution-System #2908 |
| CVE-2026-111115 | CRITICAL / see advisory | Kafka broker OOM via tagged-field amplification; services are clients of internal brokers; fix needs kafka-clients 4 (Spring Boot 4) | 2026-12-28 | 2027-03-31 | Citizen-Complaint-Resolution-System #2908 |
