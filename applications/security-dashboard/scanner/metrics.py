"""Build the historical metrics payload for a repository's Metrics page.

Each tracked branch (settings.BRANCHES = master, develop) gets its full retained
build history (last 10 per service) as flat points. The browser derives the
repo-level posture line (carry-forward average across services) and the severity
area from these points, so filtering by service or time range needs no round trip.
"""
from django.conf import settings

from .models import Repository, ScanSnapshot
from .scoring import band, security_percent
from .trends import sparkline


def _branches_with_history():
    found = set(ScanSnapshot.objects.values_list("branch", flat=True).distinct())
    ordered = [b for b in settings.BRANCHES if b in found]
    return ordered or [settings.DEFAULT_BRANCH]


def repo_card(repository, branch):
    """Compact per-repo metrics summary for the estate overview card."""
    snaps = (ScanSnapshot.objects
             .filter(service__repository=repository, branch=branch)
             .select_related("service").order_by("created_at"))
    state, series = {}, []
    for s in snaps:
        state[s.service_id] = {
            "sec": security_percent(s.code_score, s.image_score) or 0,
            "c": s.critical, "h": s.high, "tot": s.total}
        vals = list(state.values())
        series.append(round(sum(v["sec"] for v in vals) / len(vals)))
    if not series:
        return None
    pts = [{"pct": v, "total": 0} for v in series]
    crit = sum(v["c"] for v in state.values())
    high = sum(v["h"] for v in state.values())
    total = sum(v["tot"] for v in state.values())
    secured = series[-1]
    return {
        "repo": repository, "secured": secured, "band": band(secured),
        "delta": secured - series[0], "builds": len(series),
        "crit": crit, "high": high, "crit_high": crit + high,
        "total": total, "services": len(state),
        "spark": sparkline(pts, w=240, h=46),
    }


def estate_metrics(branch=None):
    """All repos with build history, as cards, plus an estate roll-up."""
    present = _branches_with_history()
    branch = branch if branch in present else (
        settings.DEFAULT_BRANCH if settings.DEFAULT_BRANCH in present else present[0])
    cards = []
    for repo in Repository.objects.select_related("organization").all():
        card = repo_card(repo, branch)
        if card:
            cards.append(card)
    cards.sort(key=lambda c: (c["secured"], -c["total"]))
    secured_vals = [c["secured"] for c in cards]
    roll = {
        "repos": len(cards),
        "secured": round(sum(secured_vals) / len(secured_vals)) if secured_vals else None,
        "services": sum(c["services"] for c in cards),
        "findings": sum(c["total"] for c in cards),
        "crit_high": sum(c["crit_high"] for c in cards),
    }
    roll["band"] = band(roll["secured"])
    return {"cards": cards, "roll": roll, "branches": present, "branch": branch}


def repo_metrics(repository):
    branches = [b for b in settings.BRANCHES]
    data = {}
    for br in branches:
        snaps = (ScanSnapshot.objects
                 .filter(service__repository=repository, branch=br)
                 .select_related("service").order_by("created_at"))
        points = []
        services = set()
        for s in snaps:
            sec = security_percent(s.code_score, s.image_score)
            services.add(s.service.name)
            points.append({
                "svc": s.service.name,
                "ts": int(s.created_at.timestamp() * 1000),
                "day": s.created_at.strftime("%d %b"),
                "secured": sec if sec is not None else 0,
                "c": s.critical, "h": s.high, "m": s.medium,
                "l": s.low, "total": s.total, "build": s.build_id,
            })
        if points:
            data[br] = {"services": sorted(services), "points": points}

    present = [b for b in branches if b in data]
    default = settings.DEFAULT_BRANCH if settings.DEFAULT_BRANCH in present else (
        present[0] if present else settings.DEFAULT_BRANCH)
    return {"branches": present, "default": default, "data": data}
