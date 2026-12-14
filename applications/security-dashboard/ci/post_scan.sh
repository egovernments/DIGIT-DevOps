#!/usr/bin/env bash
# Publish one service's Trivy scans (code + image) to the security dashboard.
#
# The reusable-build engine calls this after Trivy runs, once per service. It
# POSTs to /api/v1/ingest/ (one request per kind). Auth is the dashboard's
# INGEST_TOKEN, passed as a bearer token — set it as a CI secret, never inline.
#
# Required env:  DASHBOARD_URL   e.g. https://security.digit.org/dashboard
# Optional env:  INGEST_TOKEN    bearer token (required if the dashboard sets one)
#                CODE_GATE/CODE_SCORE, IMAGE_GATE/IMAGE_SCORE  (pass|fail / 0-10)
# Args: ORG REPO SERVICE BRANCH [RUN_ID] [CODE_TRIVY_JSON] [IMAGE_TRIVY_JSON]
set -euo pipefail

: "${DASHBOARD_URL:?set DASHBOARD_URL, e.g. https://security.digit.org/dashboard}"
ORG="${1:?org}"; REPO="${2:?repo}"; SERVICE="${3:?service}"; BRANCH="${4:?branch}"
RUN_ID="${5:-}"; CODE_JSON="${6:-}"; IMAGE_JSON="${7:-}"

AUTH=(); [ -n "${INGEST_TOKEN:-}" ] && AUTH=(-H "Authorization: Bearer ${INGEST_TOKEN}")

post() {  # kind  trivy-json  gate  score
  local kind="$1" file="$2" gate="${3:-}" score="${4:-null}"
  [ -n "$file" ] && [ -f "$file" ] || { echo "· skip $kind ($SERVICE): no report file"; return 0; }
  [ -n "$score" ] || score=null
  jq -n --arg o "$ORG" --arg r "$REPO" --arg s "$SERVICE" --arg k "$kind" \
        --arg b "$BRANCH" --arg run "$RUN_ID" --arg g "$gate" --argjson sc "$score" \
        --slurpfile rep "$file" \
     '{organization:$o, repository:$r, service:$s, kind:$k, branch:$b, run_id:$run,
       pipeline:"reusable-build engine",
       gate:(if $g=="" then null else $g end), score:$sc, report:$rep[0]}' \
   | curl -fsS -X POST "$DASHBOARD_URL/api/v1/ingest/" \
       -H "Content-Type: application/json" "${AUTH[@]}" --data @- >/dev/null \
   && echo "✓ posted $kind $SERVICE@$BRANCH"
}

post code  "$CODE_JSON"  "${CODE_GATE:-}"  "${CODE_SCORE:-null}"
post image "$IMAGE_JSON" "${IMAGE_GATE:-}" "${IMAGE_SCORE:-null}"
