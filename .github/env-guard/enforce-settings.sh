#!/usr/bin/env bash
# One-time repository settings for env-guard / chart-guard enforce mode (docs/pr-guardrails/README.md).
# Run by a repo admin AFTER the App has Pull requests write (accepted on the org installation) and
# both repos can read the org secrets BUILD_APP_CLIENT_ID and BUILD_APP_PRIVATE_KEY.
# Prints what it would do; pass --apply to change anything.
#
#   .github/env-guard/enforce-settings.sh                 # dry run, all five branches + helm-charts
#   .github/env-guard/enforce-settings.sh --apply
#   BRANCHES="unified-dev unified-qa" .github/env-guard/enforce-settings.sh --apply
#
# Safe to re-run: every step checks the current state first. PRECHECK=no skips the App/secret
# check.
set -euo pipefail

APP="${APP:-digit-devops-workflows}"                            # the App's slug (needs Pull requests write)
ORG=egovernments
DD="$ORG/DIGIT-DevOps"
HC="$ORG/helm-charts"
BRANCHES="${BRANCHES:-unified-dev unified-qa uat-saas digit-lts unified-sandbox}"
HELM="${HELM:-yes}"
APPLY=no; [ "${1:-}" = "--apply" ] && APPLY=yes
RULESET_JSON="$(dirname "$0")/rulesets/env-guard.json"

run() { if [ "$APPLY" = yes ]; then "$@"; else printf '  would run:'; printf ' %q' "$@"; echo; fi; }
say() { echo "== $*"; }

say "App $APP"
if [ "${PRECHECK:-yes}" = yes ]; then
prw="$(gh api "apps/$APP" --jq '.permissions.pull_requests // "none"')"
if [ "$prw" != write ]; then echo "App $APP has Pull requests: $prw; it needs write."; exit 1; fi
for r in "$DD" $([ "$HELM" = yes ] && echo "$HC"); do
  have="$(gh api "repos/$r/actions/organization-secrets" --jq '[.secrets[].name] | map(select(. == "BUILD_APP_CLIENT_ID" or . == "BUILD_APP_PRIVATE_KEY")) | length')"
  [ "$have" = 2 ] || { echo "$r cannot read the org secrets BUILD_APP_CLIENT_ID / BUILD_APP_PRIVATE_KEY."; exit 1; }
done
fi

for b in $BRANCHES; do
  p="repos/$DD/branches/$b/protection"
  say "$DD $b"
  # Reviews: the App may merge without a human review (like kargo-unified-dev); stale approvals
  # are dismissed on push; code-owner review everywhere (digit-lts had it off).
  cur="$(gh api "$p/required_pull_request_reviews")"
  want="$(jq --arg app "$APP" '{
      dismiss_stale_reviews: true,
      require_code_owner_reviews: true,
      required_approving_review_count: (.required_approving_review_count // 1),
      bypass_pull_request_allowances: {
        users: [.bypass_pull_request_allowances.users[]?.login],
        teams: [.bypass_pull_request_allowances.teams[]?.slug],
        apps:  ([.bypass_pull_request_allowances.apps[]?.slug] + [$app] | unique) } }' <<<"$cur")"
  now="$(jq '{dismiss_stale_reviews, require_code_owner_reviews,
              apps: [.bypass_pull_request_allowances.apps[]?.slug] | sort}' <<<"$cur")"
  echo "  reviews now: $(jq -c . <<<"$now")"
  if [ "$(jq -c '{dismiss_stale_reviews, require_code_owner_reviews, apps: .bypass_pull_request_allowances.apps | sort}' <<<"$want")" != "$(jq -c . <<<"$now")" ]; then
    echo "  reviews new: $(jq -c '{dismiss_stale_reviews, require_code_owner_reviews, apps: .bypass_pull_request_allowances.apps}' <<<"$want")"
    if [ "$APPLY" = yes ]; then gh api -X PATCH "$p/required_pull_request_reviews" --input - <<<"$want" >/dev/null
    else echo "  would PATCH $p/required_pull_request_reviews"; fi
  fi
  # Push restrictions: only where they exist (unified-sandbox has none).
  if apps="$(gh api "$p/restrictions/apps" --jq '.[].slug' 2>/dev/null)"; then
    if grep -qx "$APP" <<<"$apps"; then echo "  restrictions: $APP already allowed"
    else run gh api -X POST "$p/restrictions/apps" --input - --silent <<<"[\"$APP\"]"; fi
  else
    echo "  restrictions: none on this branch"
  fi
done

say "$DD ruleset 'env-guard required' (status env-guard on: $BRANCHES; Kargo and admins bypass)"
refs="$(tr -s ' ' '\n' <<<"$BRANCHES" | grep . | jq -R '"refs/heads/" + .' | jq -s .)"
rid="$(gh api "repos/$DD/rulesets" --jq '.[] | select(.name == "env-guard required") | .id')"
if [ -z "$rid" ]; then
  body="$(jq --argjson refs "$refs" '.conditions.ref_name.include = $refs' "$RULESET_JSON")"
  echo "  create for $(jq -c . <<<"$refs")"
  if [ "$APPLY" = yes ]; then gh api -X POST "repos/$DD/rulesets" --input - <<<"$body" >/dev/null; fi
else
  rs="$(gh api "repos/$DD/rulesets/$rid")"
  body="$(jq --argjson refs "$refs" '{name, target, enforcement, conditions, bypass_actors, rules}
           | .conditions.ref_name.include = (.conditions.ref_name.include + $refs | unique)' <<<"$rs")"
  if [ "$(jq -c '.conditions.ref_name.include' <<<"$body")" = "$(jq -c '.conditions.ref_name.include | unique' <<<"$rs")" ]; then
    echo "  ruleset $rid already covers these branches"
  else
    echo "  ruleset $rid branches -> $(jq -c '.conditions.ref_name.include' <<<"$body")"
    if [ "$APPLY" = yes ]; then gh api -X PUT "repos/$DD/rulesets/$rid" --input - <<<"$body" >/dev/null; fi
  fi
fi

if [ "$HELM" = yes ]; then
  say "$HC master"
  if [ "$(gh api "repos/$HC" --jq .allow_auto_merge)" = true ]; then echo "  auto-merge already allowed"
  else run gh api -X PATCH "repos/$HC" -F allow_auto_merge=true --silent; fi
  hp="repos/$HC/branches/master/protection"
  happs="$(gh api "$hp/restrictions/apps" --jq '.[].slug')"
  if grep -qx "$APP" <<<"$happs"; then echo "  restrictions: $APP already allowed"
  else run gh api -X POST "$hp/restrictions/apps" --input - --silent <<<"[\"$APP\"]"; fi
  # Add `chart-guard` to the master ruleset's required checks, keeping everything else as it is.
  rid="$(gh api "repos/$HC/rulesets" --jq '.[] | select(.name == "master") | .id')"
  rs="$(gh api "repos/$HC/rulesets/$rid")"
  if jq -e '.rules[] | select(.type == "required_status_checks") | .parameters.required_status_checks[] | select(.context == "chart-guard")' <<<"$rs" >/dev/null; then
    echo "  ruleset $rid already requires chart-guard"
  else
    body="$(jq '{name, target, enforcement, conditions, bypass_actors,
                 rules: [.rules[] | if .type == "required_status_checks"
                   then .parameters.required_status_checks += [{context: "chart-guard"}] else . end]}' <<<"$rs")"
    echo "  ruleset $rid required checks -> $(jq -c '[.rules[] | select(.type == "required_status_checks") | .parameters.required_status_checks[].context]' <<<"$body")"
    if [ "$APPLY" = yes ]; then gh api -X PUT "repos/$HC/rulesets/$rid" --input - <<<"$body" >/dev/null
    else echo "  would PUT repos/$HC/rulesets/$rid"; fi
  fi
fi
say "done (apply=$APPLY). Next: merge the PR that sets mode: enforce for these branches."
