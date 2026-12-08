# Argo CD config-management plugin "digit-saas-helmfile": generate command (run as bash -c).
# Copied from egovernments/helm-charts helmfile/digit3-saas/argocd/helmfile.yaml.gotmpl; keep them in sync.
set -euo pipefail
export HOME=/tmp
e="${ARGOCD_ENV_DIGIT_ENV:?DIGIT_ENV missing}"
# helm-charts-ref from the environment's files, in the entry helmfile's merge order
# (environments/<env>.yaml, then environments/<env>/*.y*ml by name; later wins)
ref=""
for f in "environments/$e.yaml" $(ls "environments/$e"/*.yaml "environments/$e"/*.yml 2>/dev/null | LC_ALL=C sort); do
  [ -f "$f" ] || continue
  case "$(basename "$f")" in *secrets*) continue ;; esac
  r=$(yq -r '.deployment["helm-charts-ref"] // ""' "$f")
  [ -n "$r" ] && [ "$r" != null ] && ref=$r
done
[[ $ref =~ ^[A-Za-z0-9_./-]+$ ]] || { echo "environment $e: bad or missing deployment.helm-charts-ref '$ref'" >&2; exit 1; }
d=$(mktemp -d /tmp/hc.XXXXXX); trap 'rm -rf "$d"' EXIT
git -C "$d" init -q
git -C "$d" remote add origin https://github.com/egovernments/helm-charts.git
git -C "$d" sparse-checkout set helmfile/digit3-saas/argocd >/dev/null 2>&1
git -C "$d" fetch -q --depth 1 --filter=blob:none origin "$ref"
git -C "$d" checkout -q FETCH_HEAD
bash "$d/helmfile/digit3-saas/argocd/plugin.sh"
