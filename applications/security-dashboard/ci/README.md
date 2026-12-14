# Publishing scans to the dashboard (CI → ingest)

The reusable-build engine POSTs each Trivy scan to the dashboard so it updates
itself — no manual `import_ghpages`. One POST per service per kind (code, image)
to `POST <DASHBOARD_URL>/api/v1/ingest/`.

## Auth (via secrets, never inline)

- **Dashboard side:** set `INGEST_TOKEN` (Helm `secrets.ingestToken` or your
  `existingSecret`). When set, every POST must send `Authorization: Bearer <token>`.
- **CI side:** store the same value as a GitHub Actions secret
  (`SECURITY_DASHBOARD_TOKEN`) and the dashboard URL as a repo/org **variable**
  (`SECURITY_DASHBOARD_URL`). Nothing is hardcoded.

## Drop-in workflow step

Add after the Trivy steps in the reusable build job (per service):

```yaml
- name: Publish scan to the security dashboard
  if: always()
  env:
    DASHBOARD_URL: ${{ vars.SECURITY_DASHBOARD_URL }}       # https://security.digit.org/dashboard
    INGEST_TOKEN:  ${{ secrets.SECURITY_DASHBOARD_TOKEN }}  # = the dashboard INGEST_TOKEN
    CODE_GATE:  ${{ steps.trivy_code.outputs.gate }}        # pass | fail
    CODE_SCORE: ${{ steps.trivy_code.outputs.score }}       # 0-10
    IMAGE_GATE:  ${{ steps.trivy_image.outputs.gate }}
    IMAGE_SCORE: ${{ steps.trivy_image.outputs.score }}
  run: |
    ci/post_scan.sh \
      "${{ github.repository_owner }}" "${{ github.event.repository.name }}" \
      "$SERVICE_NAME" "${{ github.ref_name }}" "${{ github.run_id }}" \
      trivy-code.json trivy-image.json
```

`report` accepts native Trivy JSON (`{"Results":[...]}`) or a simplified
`{"findings":[{id,pkg,installed,fixed,severity,title,url}]}`. `gate`/`score` are
optional — if omitted, the gate is computed from `GATE_BLOCK_SEVERITIES`.

## One-off test

```bash
export DASHBOARD_URL=http://localhost:8000/dashboard INGEST_TOKEN=dev-token
CODE_GATE=pass CODE_SCORE=10 IMAGE_GATE=pass IMAGE_SCORE=2 \
  ci/post_scan.sh egovernments health-campaign-services egov-hrms develop 123 \
  trivy-code.json trivy-image.json
```
