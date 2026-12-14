"""Per-run (per-build) historical report pages.

The run index already exists as ScanSnapshot (one row per service/branch/run_id
with scores + severity counts + time). The full per-run findings live in the
private blob store the engine writes each build:

  <yyyy>/<mm>/<dd>/<repo>/<run_id>/<service>/ingest-{code,image}.json

So these views list runs from ScanSnapshot and fetch a run's detail from its blob
on demand -- no per-run findings are duplicated into the DB. Detail is available
for every run archived to the blob; a run whose blob is absent (or outside the
retention window) still shows its ScanSnapshot summary.
"""
from datetime import timedelta

from django.conf import settings
from django.shortcuts import get_object_or_404, render
from django.utils import timezone

from ..scoring import service_verdict
from ..exports import findings_xlsx
from ..ingestion import parse_report
from ..models import Repository, ScanSnapshot, Service
from ..scoring import score_obj
from .pages import _orgs

SEV_KEYS = ["CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN"]


def _github_run_url(org, repo, run_id):
    return f"https://github.com/{org}/{repo}/actions/runs/{run_id}" if run_id else ""


def _count(findings):
    c = {k: 0 for k in SEV_KEYS}
    for f in findings:
        c[f.get("severity", "UNKNOWN")] = c.get(f.get("severity", "UNKNOWN"), 0) + 1
    c["TOTAL"] = len(findings)
    return c


def _run_blob_names(repo_name, run_id, when, service=None):
    """Blob names for one run. The path is date-first, so derive the day from the
    snapshot time and probe it and the two neighbouring days (UTC-midnight edge).
    Returns the first non-empty match; [] when nothing is archived for the run."""
    from ..ingestion import list_blobs
    for delta in (0, -1, 1):
        day = (when + timedelta(days=delta)).strftime("%Y/%m/%d")
        prefix = f"{day}/{repo_name}/{run_id}/"
        if service:
            prefix += f"{service}/"
        names = [n for n in list_blobs(prefix) if n.endswith(".json")]
        if names:
            return names
    return []


def _snapshot_rows(qs):
    """Shape ScanSnapshot rows for a list template."""
    rows = []
    for s in qs:
        rows.append({
            "run_id": s.build_id, "branch": s.branch, "at": s.created_at,
            "score": score_obj(s.code_score, s.image_score),
            "critical": s.critical, "high": s.high, "medium": s.medium,
            "low": s.low, "total": s.total,
        })
    return rows


def service_runs(request, org, repo, service):
    """Run history for one service: every build's summary, newest first."""
    svc = get_object_or_404(
        Service, repository__organization__name=org,
        repository__name=repo, name=service)
    branch = request.GET.get("branch") or ""
    qs = svc.snapshots.all()
    if branch:
        qs = qs.filter(branch=branch)
    qs = qs.order_by("-created_at")[:200]
    rows = _snapshot_rows(qs)
    for r in rows:
        r["gh_url"] = _github_run_url(org, repo, r["run_id"])
    ctx = {
        "orgs": _orgs(), "active_org": org,
        "service": svc, "repository": svc.repository, "org": org,
        "rows": rows, "active_branch": branch,
        "branches": svc.repository.branches(),
    }
    return render(request, "scanner/service_runs.html", ctx)


def _fetch_run_findings(repo_name, service_name, run_id, when):
    """(findings, gate, archived) for one run, pulled from its blob. Each finding
    carries its `kind` (code|image). Returns ([], {}, False) when nothing is archived."""
    findings, gate, archived = [], {}, False
    if when:
        from ..ingestion import get_blob_json
        for name in _run_blob_names(repo_name, run_id, when, service_name):
            payload = get_blob_json(name)
            if not payload:
                continue
            archived = True
            kind = (payload.get("kind") or "").lower()
            gate[kind] = (payload.get("gate") or "").lower() == "pass"
            for f in parse_report(payload.get("report") or {}):
                f["kind"] = kind
                findings.append(f)
    return findings, gate, archived


def service_run(request, org, repo, service, run_id):
    """One run's report for one service: findings pulled from that run's blob."""
    svc = get_object_or_404(
        Service, repository__organization__name=org,
        repository__name=repo, name=service)
    snap = svc.snapshots.filter(build_id=run_id).order_by("-created_at").first()
    when = snap.created_at if snap else None

    findings, gate, archived = _fetch_run_findings(repo, service, run_id, when)

    if request.GET.get("export") == "xlsx":
        score = score_obj(snap.code_score, snap.image_score) if snap else {}
        has_gate = bool(gate)
        meta = {
            "title": svc.name,
            "subtitle": f"{repo} · run {run_id}",
            "scope": [("Organization", org), ("Repository", repo),
                      ("Service", svc.name),
                      ("Branch", snap.branch if snap else ""),
                      ("Run", run_id)],
            "gate": {
                "passed": (gate.get("code") and gate.get("image")) if has_gate else None,
                "label": None, "combined": score.get("pct"),
                "threshold": int(getattr(settings, "GATE_MIN_SCORE", 80)),
                "code": snap.code_score * 10 if snap and snap.code_score is not None else None,
                "image": snap.image_score * 10 if snap and snap.image_score is not None else None,
                "weights": "40% code · 60% image",
            } if has_gate else None,
            "generated": timezone.now().strftime("%Y-%m-%d %H:%M UTC"),
            "source_label": f"Run {run_id}" + ("" if archived else " (not archived)"),
        }
        return findings_xlsx(meta, findings, f"{org}_{repo}_{svc.name}_run-{run_id}")

    sev = request.GET.get("severity", "").upper()
    kind_f = request.GET.get("kind", "")
    shown = findings
    if sev in SEV_KEYS:
        shown = [f for f in shown if f.get("severity") == sev]
    if kind_f in ("code", "image"):
        shown = [f for f in shown if f.get("kind") == kind_f]
    rank = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "UNKNOWN": 4}
    shown = sorted(shown, key=lambda f: (rank.get(f.get("severity"), 5), (f.get("pkg") or "").lower()))

    ctx = {
        "orgs": _orgs(), "active_org": org,
        "service": svc, "repository": svc.repository, "org": org,
        "run_id": run_id, "gh_url": _github_run_url(org, repo, run_id),
        "snap": snap, "when": when, "archived": archived,
        "total": _count(findings), "findings": shown,
        "score": score_obj(snap.code_score, snap.image_score) if snap else None,
        "verdict": service_verdict(gate.get("code"), gate.get("image")),
        "active_sev": sev if sev in SEV_KEYS else "", "active_kind": kind_f,
    }
    return render(request, "scanner/service_run.html", ctx)


def _fkey(f):
    """Stable identity of a finding across runs: same vuln, package and location.
    Version is intentionally excluded so a package bump that keeps the CVE still
    counts as 'persisting', not fixed+new."""
    return (f.get("kind", ""), f.get("vuln_id", ""), f.get("pkg", ""), f.get("target", ""))


def _sev_counts(lst):
    c = {k: 0 for k in SEV_KEYS}
    for f in lst:
        s = f.get("severity", "UNKNOWN")
        c[s] = c.get(s, 0) + 1
    c["TOTAL"] = len(lst)
    return c


def service_diff(request, org, repo, service):
    """Diff two runs of a service: new / fixed / still-present findings.

    ?b=<run_id> is the newer run (default: latest), ?a=<run_id> the baseline
    (default: the run immediately before b). Findings come from each run's blob;
    a key of (kind, vuln_id, pkg, target) decides new vs fixed vs persisting."""
    svc = get_object_or_404(
        Service, repository__organization__name=org,
        repository__name=repo, name=service)
    snaps = list(svc.snapshots.order_by("-created_at")[:200])
    by_id = {s.build_id: s for s in snaps}
    ordered = [s.build_id for s in snaps]  # newest first

    b_id = request.GET.get("b") or (ordered[0] if ordered else "")
    a_id = request.GET.get("a") or ""
    if not a_id and b_id in ordered:
        i = ordered.index(b_id)
        a_id = ordered[i + 1] if i + 1 < len(ordered) else ""

    a_snap, b_snap = by_id.get(a_id), by_id.get(b_id)
    a_find, _, a_arch = _fetch_run_findings(
        repo, service, a_id, a_snap.created_at if a_snap else None)
    b_find, _, b_arch = _fetch_run_findings(
        repo, service, b_id, b_snap.created_at if b_snap else None)

    a_map = {_fkey(f): f for f in a_find}
    b_map = {_fkey(f): f for f in b_find}
    new = [b_map[k] for k in b_map if k not in a_map]
    fixed = [a_map[k] for k in a_map if k not in b_map]
    persist = [b_map[k] for k in b_map if k in a_map]

    rank = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "UNKNOWN": 4}
    srt = lambda lst: sorted(
        lst, key=lambda f: (rank.get(f.get("severity"), 5), (f.get("pkg") or "").lower()))

    ctx = {
        "orgs": _orgs(), "active_org": org,
        "service": svc, "repository": svc.repository, "org": org,
        "a_id": a_id, "b_id": b_id,
        "a_when": a_snap.created_at if a_snap else None,
        "b_when": b_snap.created_at if b_snap else None,
        "both_archived": bool(a_id) and a_arch and b_arch,
        "b_archived": b_arch, "has_baseline": bool(a_id),
        "groups": [
            {"label": "New findings", "rows": srt(new)},
            {"label": "Fixed", "rows": srt(fixed)},
            {"label": "Still present", "rows": srt(persist)},
        ],
        "n_new": _sev_counts(new), "n_fixed": _sev_counts(fixed),
        "n_persist": _sev_counts(persist),
        "runs": [{"run_id": s.build_id, "at": s.created_at} for s in snaps],
    }
    return render(request, "scanner/service_diff.html", ctx)


def repo_run(request, org, repo, run_id):
    """One run across a repo: every service built in that run (batch builds)."""
    repository = get_object_or_404(
        Repository, organization__name=org, name=repo)
    qs = (ScanSnapshot.objects
          .filter(service__repository=repository, build_id=run_id)
          .select_related("service").order_by("service__name"))
    rows = []
    for s in qs:
        rows.append({
            "service": s.service.name, "branch": s.branch,
            "score": score_obj(s.code_score, s.image_score),
            "critical": s.critical, "high": s.high,
            "medium": s.medium, "low": s.low, "total": s.total, "at": s.created_at,
        })
    branch = rows[0]["branch"] if rows else ""
    ctx = {
        "orgs": _orgs(), "active_org": org,
        "repository": repository, "org": org, "run_id": run_id,
        "gh_url": _github_run_url(org, repo, run_id),
        "rows": rows, "branch": branch,
        "at": rows[0]["at"] if rows else None,
    }
    return render(request, "scanner/repo_run.html", ctx)
