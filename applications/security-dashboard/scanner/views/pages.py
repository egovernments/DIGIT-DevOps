from datetime import timedelta

from django.conf import settings
from django.db.models import Case, Count, IntegerField, Max, Q, When
from django.shortcuts import get_object_or_404, redirect, render
from django.http import JsonResponse
from django.urls import reverse
from django.utils import timezone

import json

from . import build as build_mod
from ..core import cached_page
from ..exports import findings_xlsx
from ..core import view_branch
from ..scoring import service_verdict
from ..scoring import estate_metrics, repo_metrics
from ..models import (ClusterPosture, ConfigControl, Finding, ImageVuln,
                     Organization, PolicyFinding, PolicyScan,
                     Repository, Scan, Service, Suppression)
from ..scoring import score_obj, security_percent, band
from ..scoring import counts_by, counts_for, fixable_by
from ..scoring import service_series, sparkline, trend_delta
from ..scoring import estate_sla

SEV_KEYS = ["CRITICAL", "HIGH", "MEDIUM", "LOW"]


def _is_stale(last_scan):
    if not last_scan:
        return False
    return (timezone.now() - last_scan) > timedelta(days=settings.STALE_AFTER_DAYS)


def _orgs():
    return Organization.objects.annotate(n=Count("repositories")).order_by("name")


def _pick_branch(request, repository):
    """Selected branch for a per-repo view: ?branch= if it has scans, else the
    repo's default (DEFAULT_BRANCH if present, otherwise its first branch)."""
    available = repository.branches()
    q = request.GET.get("branch")
    if q and q in available:
        return q, available
    return (available[0] if available else view_branch()), available


def _score_map(scan_qs):
    """{service_id: {"code": score, "image": score}}"""
    m = {}
    for s in scan_qs.values("service_id", "kind", "score"):
        m.setdefault(s["service_id"], {})[s["kind"]] = s["score"]
    return m


def _gate_map(scan_qs):
    m = {}
    for s in scan_qs.values("service_id", "kind", "gate_passed"):
        m.setdefault(s["service_id"], {})[s["kind"]] = s["gate_passed"]
    return m


def _repo_percent(repo_ids, branch):
    """{repo_id: percent} — mean of per-service security percents on the branch."""
    scans = Scan.objects.filter(branch=branch, service__repository_id__in=repo_ids)
    per_repo = {}
    bysvc = {}
    for s in scans.values("service__repository_id", "service_id", "kind", "score"):
        bysvc.setdefault((s["service__repository_id"], s["service_id"]), {})[s["kind"]] = s["score"]
    for (rid, _sid), kinds in bysvc.items():
        p = security_percent(kinds.get("code"), kinds.get("image"))
        if p is not None:
            per_repo.setdefault(rid, []).append(p)
    return {rid: round(sum(v) / len(v)) for rid, v in per_repo.items()}


def _repo_rows(repos):
    # Each repo is summarised on its own branch-with-scans (default/develop first),
    # not one global branch: a develop-flow repo (e.g. HCMNXT) has no scans on
    # master, so a single-branch roll-up would wrongly show it as 0 services / no score.
    rows = []
    for r in repos:
        avail = r.branches()
        b = avail[0] if avail else None
        if b:
            svc = (Service.objects.filter(repository=r, scans__branch=b)
                   .values("id").distinct().count())
            p = _repo_percent([r.id], b).get(r.id)
        else:
            svc, p = 0, None
        rows.append({"repo": r, "services": svc,
                     "score": {"pct": p, "band": band(p)},
                     "last_scan": r.last_scan,
                     "stale": r.status == "live" and _is_stale(r.last_scan)})
    rows.sort(key=lambda x: x["repo"].name.lower())
    return rows


def _estate_ctx(repos, rows):
    """KPI roll-up for a set of repositories (home / org landing)."""
    live = [r for r in repos if r.status == "live"]
    scored = [r["score"]["pct"] for r in rows if r["score"]["pct"] is not None]
    secured = round(sum(scored) / len(scored)) if scored else None
    return {
        "stat_repos": len(repos), "stat_live": len(live),
        "stat_onboard": len(repos) - len(live),
        "stat_services": sum(r["services"] for r in rows),
        "stat_secured": secured, "stat_secured_band": band(secured),
    }


@cached_page()
def overview(request):
    repos = list(Repository.objects.select_related("organization").all())
    rows = _repo_rows(repos)
    ctx = {"rows": rows, "orgs": _orgs(), "active_org": "", "show_org": True}
    ctx.update(_estate_ctx(repos, rows))
    return render(request, "scanner/overview.html", ctx)


def search_api(request):
    """Lightweight global search for the command palette (repos, services, CVEs)."""
    q = (request.GET.get("q") or "").strip()
    out = {"repos": [], "services": [], "cves": []}
    if not q:
        return JsonResponse(out)
    ql = q.lower()
    for r in Repository.objects.select_related("organization"):
        if ql in r.name.lower():
            out["repos"].append({
                "name": r.name, "org": r.organization.name, "status": r.status,
                "url": reverse("repo", args=[r.organization.name, r.name]),
            })
        if len(out["repos"]) >= 8:
            break
    for s in Service.objects.select_related("repository", "repository__organization"):
        if ql in s.name.lower():
            out["services"].append({
                "name": s.name, "repo": s.repository.name,
                "org": s.repository.organization.name,
                "url": reverse("service", args=[
                    s.repository.organization.name, s.repository.name, s.name]),
            })
        if len(out["services"]) >= 8:
            break
    vids = (Finding.objects.filter(vuln_id__icontains=q)
            .values_list("vuln_id", flat=True).distinct()[:8])
    for vid in vids:
        out["cves"].append({"id": vid, "url": reverse("cve_groups") + "?q=" + vid})
    return JsonResponse(out)


def _active_suppressions():
    """Map of vuln_id -> Suppression for currently-active risk acceptances."""
    now = timezone.now()
    out = {}
    for s in Suppression.objects.all():
        if s.expires_at is None or s.expires_at > now:
            out[s.vuln_id] = s
    return out


def suppress_cve(request):
    """Accept the risk for a CVE (POST), or reinstate it (POST action=reinstate)."""
    if request.method != "POST":
        return redirect("cve_groups")
    allowed, _user = build_mod.can_suppress(request)
    if not allowed:
        return redirect(request.POST.get("next") or reverse("cve_groups"))
    vuln_id = (request.POST.get("vuln_id") or "").strip()
    action = request.POST.get("action", "accept")
    nxt = request.POST.get("next") or reverse("cve_groups")
    if not vuln_id:
        return redirect(nxt)
    if action == "reinstate":
        Suppression.objects.filter(vuln_id=vuln_id).delete()
        return redirect(nxt)
    reason = (request.POST.get("reason") or "").strip()
    if not reason:
        return redirect(nxt)
    days = request.POST.get("expiry_days", "")
    expires = None
    try:
        d = int(days)
        if d > 0:
            expires = timezone.now() + timedelta(days=d)
    except (TypeError, ValueError):
        expires = None
    who = build_mod._oauth_user(request) or "dashboard"
    Suppression.objects.update_or_create(
        vuln_id=vuln_id,
        defaults={"reason": reason[:2000], "accepted_by": who[:160], "expires_at": expires},
    )
    return redirect(nxt)


def cve_groups(request):
    """CVE blast-radius: one row per vulnerability, aggregated across the estate."""
    branch, branches = _pick_estate_branch(request)
    base = Finding.objects.filter(scan__branch=branch).select_related(
        "scan", "scan__service", "scan__service__repository",
        "scan__service__repository__organization")
    sev = request.GET.get("severity", "").upper()
    q = (request.GET.get("q") or "").strip()
    if sev in SEV_KEYS:
        base = base.filter(severity=sev)
    if q:
        base = base.filter(Q(vuln_id__icontains=q) | Q(pkg__icontains=q) | Q(title__icontains=q))

    rank = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
    groups = {}
    for f in base:
        svc = f.scan.service
        repo = svc.repository
        g = groups.get(f.vuln_id)
        if g is None:
            g = groups[f.vuln_id] = {
                "vuln_id": f.vuln_id, "severity": f.severity, "title": f.title,
                "url": f.url, "pkgs": set(), "fixed": set(), "services": {},
                "repos": set(), "kinds": set(), "occ": 0,
            }
        if rank.get(f.severity, 9) < rank.get(g["severity"], 9):
            g["severity"] = f.severity
        if f.pkg:
            g["pkgs"].add(f.pkg)
        if f.fixed:
            g["fixed"].add(f.fixed)
        g["repos"].add(repo.name)
        g["kinds"].add(f.scan.kind)
        g["services"][(repo.organization.name, repo.name, svc.name)] = True
        g["occ"] += 1
        if not g["title"] and f.title:
            g["title"] = f.title
        if not g["url"] and f.url:
            g["url"] = f.url

    supp = _active_suppressions()
    rows = []
    for g in groups.values():
        svcs = sorted(
            [{"org": k[0], "repo": k[1], "svc": k[2]} for k in g["services"]],
            key=lambda x: (x["repo"].lower(), x["svc"].lower()))
        s = supp.get(g["vuln_id"])
        rows.append({
            "vuln_id": g["vuln_id"], "severity": g["severity"], "title": g["title"],
            "url": g["url"], "pkgs": sorted(g["pkgs"]), "fixed": sorted(g["fixed"]),
            "n_services": len(g["services"]), "n_repos": len(g["repos"]),
            "kinds": sorted(g["kinds"]), "occ": g["occ"], "services": svcs,
            "fixable": bool(g["fixed"]),
            "suppressed": s is not None,
            "supp_reason": s.reason if s else "",
            "supp_by": s.accepted_by if s else "",
            "supp_expires": s.expires_at if s else None,
        })
    # suppressed CVEs sink to the bottom; otherwise by severity then blast radius
    rows.sort(key=lambda r: (r["suppressed"], rank.get(r["severity"], 9),
                             -r["n_services"], r["vuln_id"]))

    active = [r for r in rows if not r["suppressed"]]
    summary = {
        "cves": len(rows),
        "fixable": sum(1 for r in active if r["fixable"]),
        "crit_high": sum(1 for r in active if r["severity"] in ("CRITICAL", "HIGH")),
        "widest": max((r["n_services"] for r in rows), default=0),
        "suppressed": sum(1 for r in rows if r["suppressed"]),
    }
    widest = summary["widest"] or 1
    for r in rows:
        r["bar"] = round(100 * r["n_services"] / widest)
    can_supp, supp_user = build_mod.can_suppress(request)
    ctx = {
        "orgs": _orgs(), "active_org": "", "active_nav": "findings",
        "rows": rows, "summary": summary, "branch": branch, "branches": branches,
        "active_sev": sev if sev in SEV_KEYS else "", "q": request.GET.get("q", ""),
        "full_path": request.get_full_path(),
        "can_suppress": can_supp, "supp_user": supp_user,
        "supp_team": settings.SUPPRESS_ALLOWED_TEAM,
    }
    return render(request, "scanner/cve_groups.html", ctx)


def org_view(request, org):
    organization = get_object_or_404(Organization, name=org)
    repos = list(organization.repositories.select_related("organization").all())
    rows = _repo_rows(repos)
    ctx = {"rows": rows, "orgs": _orgs(), "organization": organization,
           "active_org": org, "show_org": False}
    ctx.update(_estate_ctx(repos, rows))
    return render(request, "scanner/org.html", ctx)


def _service_rows(repository, branch):
    services = list(repository.services.filter(scans__branch=branch).distinct())
    counts = counts_by(
        Finding.objects.filter(scan__branch=branch, scan__service__repository=repository),
        "scan__service_id")
    smap = _score_map(Scan.objects.filter(branch=branch, service__repository=repository))
    gmap = _gate_map(Scan.objects.filter(branch=branch, service__repository=repository))
    fmap = fixable_by(
        Finding.objects.filter(scan__branch=branch, scan__service__repository=repository),
        "scan__service_id")
    rows = []
    for s in services:
        sc = smap.get(s.id, {})
        g = gmap.get(s.id, {})
        c = counts.get(s.id, {})
        rows.append({
            "service": s, "counts": c, "total": c.get("TOTAL", 0),
            "kinds": sorted(sc.keys()), "fixable": fmap.get(s.id, 0),
            "stale": _is_stale(s.last_scan),
            "score": score_obj(sc.get("code"), sc.get("image")),
            "verdict": service_verdict(g.get("code"), g.get("image")),
        })
    rows.sort(key=lambda x: x["service"].name.lower())
    return rows


def repo_view(request, org, repo):
    """Repo CI home — build + secure landing."""
    repository = get_object_or_404(Repository, organization__name=org, name=repo)
    branch, branches = _pick_branch(request, repository)
    rows = _service_rows(repository, branch)
    blocked = [r for r in rows if r["verdict"]["key"] in ("failed", "image_blocked", "code_blocked")]
    clean = [r for r in rows if r["total"] == 0 or (r["score"]["pct"] or 0) >= 90]
    scored = [r["score"]["pct"] for r in rows if r["score"]["pct"] is not None]
    recent = sorted(rows, key=lambda r: r["service"].last_scan or r["service"].name,
                    reverse=True)[:6]
    last = recent[0] if recent else None
    secured = round(sum(scored) / len(scored)) if scored else None
    cb, user, level = build_mod.can_build(request, org, repo)
    ctx = {
        "repository": repository, "branch": branch, "branches": branches,
        "stat_services": len(rows), "stat_blocked": len(blocked), "stat_clean": len(clean),
        "stat_secured": secured, "stat_secured_band": band(secured),
        "last_build": last, "recent": recent,
        "can_build": cb, "oauth_user": user, "access_level": level,
        "dispatch_enabled": settings.BUILD_DISPATCH_ENABLED,
        "orgs": _orgs(), "active_org": org,
    }
    return render(request, "scanner/repo_home.html", ctx)


def repo_security(request, org, repo):
    repository = get_object_or_404(Repository, organization__name=org, name=repo)
    branch, branches = _pick_branch(request, repository)
    rows = _service_rows(repository, branch)
    repo_total = counts_for(
        Finding.objects.filter(scan__branch=branch, scan__service__repository=repository))
    ctx = {"repository": repository, "rows": rows, "repo_total": repo_total,
           "orgs": _orgs(), "active_org": org, "branch": branch, "branches": branches}
    return render(request, "scanner/repo.html", ctx)


def _pick_estate_branch(request):
    branches = [b for b in settings.BRANCHES]
    b = request.GET.get("branch")
    if b in branches:
        return b, branches
    default = settings.DEFAULT_BRANCH if settings.DEFAULT_BRANCH in branches else branches[0]
    return default, branches


@cached_page()
def findings_view(request):
    """Estate-wide vulnerability explorer across every scanned service."""
    branch, branches = _pick_estate_branch(request)
    base = Finding.objects.filter(scan__branch=branch).select_related(
        "scan", "scan__service", "scan__service__repository",
        "scan__service__repository__organization")
    summary = counts_for(base)
    fixable_total = base.exclude(fixed="").count()

    sev = request.GET.get("severity", "").upper()
    kind = request.GET.get("kind", "")
    q = (request.GET.get("q") or "").strip()
    only_fixable = request.GET.get("fixable") == "1"
    qs = base
    if sev in SEV_KEYS:
        qs = qs.filter(severity=sev)
    if kind in ("code", "image"):
        qs = qs.filter(scan__kind=kind)
    if only_fixable:
        qs = qs.exclude(fixed="")
    if q:
        qs = qs.filter(Q(vuln_id__icontains=q) | Q(pkg__icontains=q) | Q(title__icontains=q))

    order = Case(
        When(severity="CRITICAL", then=0), When(severity="HIGH", then=1),
        When(severity="MEDIUM", then=2), When(severity="LOW", then=3),
        default=4, output_field=IntegerField())
    qs = qs.annotate(_rank=order).order_by(
        "_rank", "scan__service__repository__name", "pkg")

    if request.GET.get("export") == "xlsx":
        bits = []
        if sev in SEV_KEYS:
            bits.append(sev.title())
        if kind in ("code", "image"):
            bits.append(kind)
        if only_fixable:
            bits.append("fixable")
        if q:
            bits.append(f'"{q}"')
        scope = [("Scope", "Estate-wide"), ("Branch", branch)]
        if bits:
            scope.append(("Filter", ", ".join(bits)))
        meta = {
            "title": "Estate", "subtitle": f"all services · {branch}",
            "scope": scope,
            "generated": timezone.now().strftime("%Y-%m-%d %H:%M UTC"),
            "source_label": "Estate-wide vulnerability explorer",
        }
        export_cap = 20000
        return findings_xlsx(meta, list(qs[:export_cap]), f"estate_findings_{branch}")

    matched = qs.count()
    cap = 400
    rows = list(qs[:cap])
    ctx = {
        "orgs": _orgs(), "active_org": "", "active_nav": "findings",
        "rows": rows, "matched": matched, "cap": cap, "shown": len(rows),
        "summary": summary, "fixable_total": fixable_total,
        "branch": branch, "branches": branches,
        "active_sev": sev if sev in SEV_KEYS else "",
        "active_kind": kind if kind in ("code", "image") else "",
        "only_fixable": only_fixable, "q": request.GET.get("q", ""),
    }
    return render(request, "scanner/findings.html", ctx)


@cached_page()
def sla_view(request):
    """Remediation SLA board: services carrying open critical/high findings past
    their SLA window, worst first. Age is exposure age -- see scoring.sla."""
    data = estate_sla(request.GET.get("branch"))
    ctx = {"orgs": _orgs(), "active_org": "", "active_nav": "sla"}
    ctx.update(data)
    return render(request, "scanner/sla.html", ctx)


def onboarding_view(request):
    """Onboarding status of the estate + register a repo into the pipeline."""
    if request.method == "POST":
        org_name = (request.POST.get("organization") or "").strip()
        repo_name = (request.POST.get("repository") or "").strip()
        pipeline = (request.POST.get("pipeline") or "").strip()
        if org_name and repo_name:
            org, _ = Organization.objects.get_or_create(name=org_name)
            repo, _ = Repository.objects.get_or_create(organization=org, name=repo_name)
            if pipeline:
                repo.pipeline = pipeline
            if repo.status == "not_onboarded":
                repo.status = "in_progress"
            repo.save()
        return redirect("onboarding")

    repos = list(Repository.objects.select_related("organization").all())
    counts = {r["repository"]: r["n"] for r in
              Service.objects.values("repository").annotate(n=Count("id", distinct=True))}
    def deco(r):
        return {"repo": r, "services": counts.get(r.id, 0)}
    live = [deco(r) for r in repos if r.status == "live"]
    in_progress = [deco(r) for r in repos if r.status == "in_progress"]
    pending = [deco(r) for r in repos if r.status == "not_onboarded"]
    ctx = {"orgs": _orgs(), "active_org": "", "active_nav": "onboarding",
           "live": live, "in_progress": in_progress, "pending": pending,
           "total": len(repos), "default_org": settings.ESTATE_DEFAULT_ORG}
    return render(request, "scanner/onboarding.html", ctx)


def _sev_rank():
    return Case(
        When(severity="CRITICAL", then=0), When(severity="HIGH", then=1),
        When(severity="MEDIUM", then=2), When(severity="LOW", then=3),
        default=4, output_field=IntegerField())


def _bars(rows, key, limit=None):
    rows = list(rows)
    mx = max((r["n"] for r in rows), default=1) or 1
    out = [{"label": r[key] or "—", "n": r["n"], "pct": round(r["n"] * 100 / mx),
            "category": r.get("category", "")} for r in rows]
    return out[:limit] if limit else out


def policies_view(request):
    """Back-compat: the old flat Policies page now lives inside a cluster."""
    cluster = request.GET.get("cluster") or settings.POSTURE_DEFAULT_CLUSTER
    return redirect("cluster_policies", cluster=cluster)


# ----- Multi-cluster security posture (Kubescape + Kyverno) -----

def _known_clusters():
    """Every cluster we have any posture data for, default first."""
    names = set(ClusterPosture.objects.values_list("cluster", flat=True))
    names |= set(PolicyScan.objects.values_list("cluster", flat=True))
    default = settings.POSTURE_DEFAULT_CLUSTER
    names.add(default)
    rest = sorted(n for n in names if n != default)
    return [default] + rest


def _score_band(pct):
    if pct is None:
        return ""
    return "excellent" if pct >= 90 else "good" if pct >= 70 else "fair" if pct >= 50 else "poor"


@cached_page()
@cached_page()
def security_home(request):
    """Top-level posture across clusters: one card per cluster."""
    cards = []
    postures = {p.cluster: p for p in ClusterPosture.objects.all()}
    pscans = {p.cluster: p for p in PolicyScan.objects.all()}
    pol_fail = dict(PolicyFinding.objects.values_list("cluster").annotate(n=Count("id")))
    for name in _known_clusters():
        p = postures.get(name)
        ps = pscans.get(name)
        cards.append({
            "cluster": name, "posture": p,
            "reachable": (p.reachable if p else None),
            "not_onboarded": bool(p and not p.reachable and p.reason.startswith("not-onboarded")),
            "compliance": (p.compliance_score if p else None),
            "band": _score_band(p.compliance_score if p else None),
            "controls_failing": (p.controls_failing if p else None),
            "cve_critical": (p.cve_critical_unique if p else None),
            "images": (p.cve_images if p else None),
            "policies_failing": pol_fail.get(name, 0),
            "policy_pass": (ps.pass_count if ps else 0),
            "policy_fail": (ps.fail_count if ps else 0),
            "scanned": (p.scanned_at if p else (ps.scanned_at if ps else None)),
        })
    scored = [c["compliance"] for c in cards if c["compliance"] is not None]
    ctx = {
        "orgs": _orgs(), "active_org": "", "active_nav": "security",
        "cards": cards,
        "n_clusters": len(cards),
        "avg_compliance": round(sum(scored) / len(scored), 1) if scored else None,
        "avg_band": _score_band(round(sum(scored) / len(scored)) if scored else None),
        "total_critical": sum(c["cve_critical"] or 0 for c in cards),
        "total_failing": sum(c["controls_failing"] or 0 for c in cards),
    }
    return render(request, "scanner/security_home.html", ctx)


def _cluster_base(cluster, tab):
    posture = ClusterPosture.objects.filter(cluster=cluster).first()
    pscan = PolicyScan.objects.filter(cluster=cluster).first()
    pol_fail = PolicyFinding.objects.filter(cluster=cluster).count()
    return {
        "orgs": _orgs(), "active_org": "", "active_nav": "security",
        "cluster": cluster, "tab": tab, "posture": posture, "pscan": pscan,
        "clusters": _known_clusters(),
        "policies_failing": pol_fail,
        "policy_total": pol_fail,
        "has_ks": posture is not None,
        "band": _score_band(posture.compliance_score if posture else None),
    }


@cached_page()
def cluster_view(request, cluster):
    """Per-cluster Overview tab: headline compliance + where the risk is."""
    ctx = _cluster_base(cluster, "overview")
    p = ctx["posture"]
    base = ConfigControl.objects.filter(cluster=cluster)
    top_fail = base.filter(failed__gt=0).order_by("score", "-failed")[:7]
    top_fail_bars = _bars(
        [{"label": f"{c.control_id} {c.name}"[:60] or c.control_id, "n": c.failed,
          "category": c.severity} for c in top_fail], "label")
    ns_rows = (PolicyFinding.objects.filter(cluster=cluster)
               .values("namespace").annotate(n=Count("id")).order_by("-n")[:10])
    segs = []
    if p:
        counts = [("crit", "Critical", p.fail_critical), ("high", "High", p.fail_high),
                  ("med", "Medium", p.fail_medium), ("low", "Low", p.fail_low)]
        tot = sum(n for _, _, n in counts) or 1
        segs = [{"cls": c, "label": lbl, "n": n, "pct": round(n * 100 / tot, 2)}
                for c, lbl, n in counts]
    ctx.update({
        "top_fail": top_fail, "top_fail_bars": top_fail_bars, "segs": segs,
        "worst_ns_bars": _bars([{"label": r["namespace"] or "—", "n": r["n"]} for r in ns_rows], "label"),
        "cve_lead": (p.cve_critical_unique if p else 0),
    })
    return render(request, "scanner/cluster_overview.html", ctx)


@cached_page()
def cluster_config(request, cluster):
    """Configuration tab: every Kubescape control, worst first, filterable."""
    ctx = _cluster_base(cluster, "config")
    base = ConfigControl.objects.filter(cluster=cluster)
    sections = sorted({c for c in base.values_list("section", flat=True) if c})
    sev = request.GET.get("severity", "").lower()
    section = request.GET.get("section", "")
    show = request.GET.get("show", "failing")
    q = (request.GET.get("q") or "").strip()
    qs = base
    if show == "failing":
        qs = qs.filter(failed__gt=0)
    if sev in ("critical", "high", "medium", "low"):
        qs = qs.filter(severity=sev)
    if section:
        qs = qs.filter(section=section)
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(control_id__icontains=q)
                       | Q(description__icontains=q))
    rank = Case(When(severity="critical", then=0), When(severity="high", then=1),
                When(severity="medium", then=2), When(severity="low", then=3),
                default=4, output_field=IntegerField())
    rows = list(qs.annotate(_r=rank).order_by("score", "_r", "-failed"))
    top = base.filter(failed__gt=0).order_by("score", "-failed")[:8]
    ctx.update({
        "rows": rows, "sections": sections, "total_controls": base.count(),
        "failing": base.filter(failed__gt=0).count(),
        "bars": _bars([{"label": f"{c.control_id} · {c.name}"[:58] or c.control_id,
                        "n": c.failed, "category": c.severity} for c in top], "label"),
        "active_sev": sev, "active_section": section, "show": show, "q": request.GET.get("q", ""),
    })
    return render(request, "scanner/cluster_config.html", ctx)


@cached_page()
def cluster_images(request, cluster):
    """Image CVEs tab: images running on the cluster, worst by critical."""
    ctx = _cluster_base(cluster, "images")
    base = ImageVuln.objects.filter(cluster=cluster)
    sev = request.GET.get("severity", "")
    q = (request.GET.get("q") or "").strip()
    qs = base
    if sev == "critical":
        qs = qs.filter(critical__gt=0)
    elif sev == "high":
        qs = qs.filter(high__gt=0)
    if q:
        qs = qs.filter(image__icontains=q)
    rows = list(qs.order_by("-critical", "-high", "image"))
    top = base.order_by("-critical", "-high")[:12]
    ctx.update({
        "rows": rows, "shown": len(rows), "total_images": base.count(),
        "bars": _bars([{"label": iv.image.rsplit("/", 1)[-1][:52], "n": iv.critical}
                       for iv in top if iv.critical], "label"),
        "active_sev": sev, "q": request.GET.get("q", ""),
    })
    return render(request, "scanner/cluster_images.html", ctx)


@cached_page()
def cluster_policies(request, cluster):
    """Policies tab: Kyverno violations, same digestible format as before."""
    ctx = _cluster_base(cluster, "policies")
    scan = ctx["pscan"]
    base = PolicyFinding.objects.filter(cluster=cluster)

    by_policy = base.values("policy", "category").annotate(n=Count("id")).order_by("-n")
    by_ns = base.values("namespace").annotate(n=Count("id")).order_by("-n")
    by_cat = base.values("category").annotate(n=Count("id")).order_by("-n")
    sev_counts = {r["severity"]: r["n"] for r in base.values("severity").annotate(n=Count("id"))}
    kinds = [r["resource_kind"] for r in base.values("resource_kind").annotate(n=Count("id")).order_by("-n")]
    workloads = base.values("namespace", "resource_kind", "resource_name").distinct().count()

    ns = request.GET.get("namespace", "")
    pol = request.GET.get("policy", "")
    cat = request.GET.get("category", "")
    sev = request.GET.get("severity", "").upper()
    kind = request.GET.get("kind", "")
    q = (request.GET.get("q") or "").strip()
    qs = base
    if ns:
        qs = qs.filter(namespace=ns)
    if pol:
        qs = qs.filter(policy=pol)
    if cat:
        qs = qs.filter(category=cat)
    if sev:
        qs = qs.filter(severity=sev)
    if kind:
        qs = qs.filter(resource_kind=kind)
    if q:
        qs = qs.filter(Q(message__icontains=q) | Q(resource_name__icontains=q)
                       | Q(policy__icontains=q))
    qs = qs.annotate(_r=_sev_rank()).order_by("_r", "namespace", "resource_name")
    matched = qs.count()
    cap = 500
    rows = list(qs[:cap])

    total = base.count()
    pass_c = scan.pass_count if scan else 0
    pass_rate = round(pass_c * 100 / (pass_c + total)) if (pass_c + total) else None
    ctx.update({
        "scan": scan, "total": total,
        "rows": rows, "matched": matched, "cap": cap, "shown": len(rows),
        "pass_rate": pass_rate, "pass_count": pass_c,
        "ns_affected": by_ns.count(), "workloads": workloads,
        "policies_failing": by_policy.count(),
        "sev_counts": sev_counts,
        "bars_policy": _bars(by_policy, "policy", 8),
        "bars_ns": _bars(by_ns, "namespace", 10),
        "bars_cat": _bars(by_cat, "category"),
        "namespaces": [r["namespace"] for r in by_ns if r["namespace"]],
        "policy_list": sorted({r["policy"] for r in by_policy if r["policy"]}),
        "category_list": [r["category"] for r in by_cat if r["category"]],
        "kinds": [k for k in kinds if k],
        "active_ns": ns, "active_pol": pol, "active_cat": cat,
        "active_sev": sev, "active_kind": kind, "q": request.GET.get("q", ""),
    })
    return render(request, "scanner/cluster_policies.html", ctx)


def build_home(request):
    """Pick a repository, then proceed to its Code Build dispatcher."""
    repos = list(Repository.objects.select_related("organization").all())
    counts = {r["repository"]: r["n"] for r in
              Service.objects.values("repository").annotate(n=Count("id", distinct=True))}
    q = (request.GET.get("q") or "").strip().lower()
    rows = []
    for r in repos:
        if q and q not in r.name.lower() and q not in r.organization.name.lower():
            continue
        rows.append({"repo": r, "services": counts.get(r.id, 0)})
    rows.sort(key=lambda x: (x["repo"].status != "live", x["repo"].name.lower()))
    ctx = {"orgs": _orgs(), "active_org": "", "active_nav": "build",
           "rows": rows, "q": request.GET.get("q", ""),
           "live": sum(1 for x in rows if x["repo"].status == "live")}
    return render(request, "scanner/build_home.html", ctx)


@cached_page()
def metrics_home(request):
    """Estate-wide metrics: every repo with build history as a card."""
    data = estate_metrics(request.GET.get("branch"))
    ctx = {"orgs": _orgs(), "active_org": "", "active_nav": "metrics",
           "cards": data["cards"], "roll": data["roll"],
           "branches": data["branches"], "branch": data["branch"]}
    return render(request, "scanner/metrics_home.html", ctx)


def repo_metrics_view(request, org, repo):
    """Historical security metrics for a repo: trends, severity mix, per-service."""
    repository = get_object_or_404(Repository, organization__name=org, name=repo)
    payload = repo_metrics(repository)
    ctx = {
        "repository": repository, "orgs": _orgs(), "active_org": org,
        "active_nav": "metrics",
        "metrics_json": json.dumps(payload),
        "has_data": bool(payload["branches"]),
        "default_branch": payload["default"],
    }
    return render(request, "scanner/metrics.html", ctx)


def exec_digest(request):
    """Printable one-page executive summary: estate posture, top-exposed repos,
    SLA breaches and cluster posture, all on a single branch snapshot."""
    em = estate_metrics(request.GET.get("branch"))
    branch = em["branch"]
    sla = estate_sla(branch)
    top_repos = em["cards"][:8]
    for c in top_repos:
        c["score"] = {"pct": c["secured"], "band": c["band"]}

    postures = list(ClusterPosture.objects.all())
    compl = [p.compliance_score for p in postures if p.compliance_score is not None]
    avg_compliance = round(sum(compl) / len(compl), 1) if compl else None
    posture = {
        "clusters": len(postures),
        "avg_compliance": avg_compliance, "band": _score_band(avg_compliance),
        "critical": sum((p.cve_critical_unique or 0) for p in postures),
        "controls_failing": sum((p.controls_failing or 0) for p in postures),
        "policies_failing": PolicyFinding.objects.count(),
    }
    ctx = {
        "orgs": _orgs(), "active_org": "", "active_nav": "digest",
        "roll": em["roll"], "branch": branch, "branches": em["branches"],
        "top_repos": top_repos,
        "sla": sla["roll"], "sla_rows": sla["rows"][:8],
        "sla_thresholds": sla["thresholds"],
        "posture": posture,
        "generated": timezone.now(),
    }
    return render(request, "scanner/exec_digest.html", ctx)


def service_view(request, org, repo, service):
    svc = get_object_or_404(
        Service, repository__organization__name=org,
        repository__name=repo, name=service)
    branch, branches = _pick_branch(request, svc.repository)
    base = Finding.objects.filter(scan__service=svc, scan__branch=branch).select_related("scan")
    total = counts_for(base)
    smap = _score_map(svc.scans.filter(branch=branch))
    gmap = _gate_map(svc.scans.filter(branch=branch))
    sc = smap.get(svc.id, {})
    g = gmap.get(svc.id, {})
    sev = request.GET.get("severity", "").upper()
    qs = base.filter(severity=sev) if sev in SEV_KEYS else base
    active_sev = sev if sev in SEV_KEYS else ""
    kind = request.GET.get("kind", "")
    if kind in ("code", "image"):
        qs = qs.filter(scan__kind=kind)
    rank = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "UNKNOWN": 4}
    findings = sorted(qs, key=lambda f: (rank.get(f.severity, 5), f.pkg.lower()))
    series = service_series(svc, branch)
    svc_score = score_obj(sc.get("code"), sc.get("image"))

    # Per-kind breakdown so the page shows code vs image side by side, and the
    # headline/gate use the engine's precise percent (matches what blocks the build).
    scans = {s.kind: s for s in svc.scans.filter(branch=branch)}
    weights = {"code": float(getattr(settings, "CODE_WEIGHT", 0.4)),
               "image": float(getattr(settings, "IMAGE_WEIGHT", 0.6))}
    kind_scores, wsum, combined = [], 0.0, 0.0
    for k in ("code", "image"):
        s = scans.get(k)
        if s is None:
            continue
        kpct = s.score_pct
        if kpct is None and s.score is not None:
            kpct = s.score * 10
        kbase = base.filter(scan__kind=k)
        kind_scores.append({
            "kind": k,
            "pct": round(kpct, 1) if kpct is not None else None,
            "band": band(kpct),
            "count": kbase.count(),
            "fixable": kbase.exclude(fixed="").count(),
            "unfixable": kbase.filter(fixed="").count(),
            "passed": s.gate_passed,
        })
        if kpct is not None:
            combined += kpct * weights[k]
            wsum += weights[k]
    combined_pct = round(combined / wsum, 1) if wsum else svc_score.get("pct")
    precise = {"pct": combined_pct, "band": band(combined_pct)} if combined_pct is not None else svc_score

    threshold = int(getattr(settings, "GATE_MIN_SCORE", 80))
    pct = combined_pct
    gate = {
        "threshold": threshold,
        "score": pct,
        "passed": pct is not None and pct >= threshold,
        "evaluated": pct is not None,
    }

    if request.GET.get("export") == "xlsx":
        km = {d["kind"]: d for d in kind_scores}
        meta = {
            "title": svc.name,
            "subtitle": f"{svc.repository.name} · {branch}",
            "scope": [("Organization", org), ("Repository", svc.repository.name),
                      ("Service", svc.name), ("Branch", branch)],
            "gate": {
                "passed": gate["passed"] if gate["evaluated"] else None,
                "label": None, "combined": pct, "threshold": threshold,
                "code": (km.get("code") or {}).get("pct"),
                "image": (km.get("image") or {}).get("pct"),
                "weights": "40% code · 60% image",
            } if gate["evaluated"] else None,
            "generated": timezone.now().strftime("%Y-%m-%d %H:%M UTC"),
            "source_label": f"Per-service findings on branch {branch}",
        }
        return findings_xlsx(meta, base, f"{org}_{svc.repository.name}_{svc.name}_{branch}")

    ctx = {
        "service": svc, "repository": svc.repository, "branch": branch, "branches": branches,
        "total": total, "findings": findings,
        "fixable": base.exclude(fixed="").count(),
        "unfixable": base.filter(fixed="").count(),
        "gate": gate,
        "kind_scores": kind_scores,
        "kind_map": {d["kind"]: d for d in kind_scores},
        "score": precise,
        "verdict": service_verdict(g.get("code"), g.get("image")),
        "spark": sparkline(series), "trend": trend_delta(series), "builds": len(series),
        "stale": _is_stale(svc.last_scan),
        "active_sev": active_sev, "active_kind": kind,
        "orgs": _orgs(), "active_org": org,
    }
    return render(request, "scanner/service.html", ctx)
