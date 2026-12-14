"""Severity 'exposure age' and SLA-breach roll-up for the estate.

The dashboard keeps per-build severity *counts* (ScanSnapshot), not a history of
individual findings, so age here is exposure age: how long a service has
*continuously* carried at least one open finding of a severity, measured from the
build at which the current unbroken streak began. A service whose latest build is
clean of that severity has no open exposure. Exposure age is compared to a
per-severity SLA (configurable) to flag breaches -- the signal leadership wants:
"this service has carried open criticals for 42 days; the SLA is 7."
"""
from django.conf import settings
from django.utils import timezone

from ..models import ScanSnapshot

# Only critical/high are actionable enough to drive the SLA board; medium/low
# thresholds still exist in settings and are surfaced in the legend.
SLA_SEVERITIES = ["critical", "high"]


def sla_thresholds():
    """{severity: days} SLA window per severity (0 = no SLA)."""
    return {
        "critical": int(getattr(settings, "SLA_CRITICAL_DAYS", 7)),
        "high": int(getattr(settings, "SLA_HIGH_DAYS", 30)),
        "medium": int(getattr(settings, "SLA_MEDIUM_DAYS", 90)),
        "low": int(getattr(settings, "SLA_LOW_DAYS", 180)),
    }


def _streak_start(snaps, attr):
    """created_at at which the current unbroken run of getattr(s, attr) > 0 began,
    or None when the latest snapshot is clean of that severity. `snaps` ascending."""
    if not snaps or getattr(snaps[-1], attr) <= 0:
        return None
    start = snaps[-1].created_at
    for s in reversed(snaps):
        if getattr(s, attr) > 0:
            start = s.created_at
        else:
            break
    return start


def _exposure(snaps, attr, now, sla_days):
    """{count, since, age, sla, breached, over} for one severity, or None if clean."""
    since = _streak_start(snaps, attr)
    if since is None:
        return None
    age = (now - since).days
    breached = sla_days > 0 and age > sla_days
    return {
        "count": getattr(snaps[-1], attr),
        "since": since, "age": age, "sla": sla_days,
        "breached": breached, "over": max(age - sla_days, 0) if sla_days else 0,
    }


def estate_sla(branch=None):
    """Per-service exposure age + SLA breaches for a branch, worst first.

    Returns {rows, roll, branch, branches, thresholds}. A row is included only
    when the service currently has an open critical or high exposure."""
    branches = list(settings.BRANCHES)
    branch = branch if branch in branches else settings.DEFAULT_BRANCH
    if branch not in branches:
        branch = branches[0] if branches else "master"
    th = sla_thresholds()
    now = timezone.now()

    snaps = (ScanSnapshot.objects.filter(branch=branch)
             .select_related("service", "service__repository",
                             "service__repository__organization")
             .order_by("service_id", "created_at"))
    by_service = {}
    for s in snaps:
        by_service.setdefault(s.service_id, []).append(s)

    rows = []
    for group in by_service.values():
        svc = group[-1].service
        crit = _exposure(group, "critical", now, th["critical"])
        high = _exposure(group, "high", now, th["high"])
        if not crit and not high:
            continue
        rows.append({
            "service": svc, "repository": svc.repository,
            "organization": svc.repository.organization,
            "critical": crit, "high": high,
            # sort key: breaching criticals first, then oldest exposure
            "_rank": (-(crit["breached"] if crit else 0),
                      -(crit["age"] if crit else -1),
                      -(high["age"] if high else -1)),
        })
    rows.sort(key=lambda r: r["_rank"])

    roll = {
        "open_crit": sum(1 for r in rows if r["critical"]),
        "breach_crit": sum(1 for r in rows if r["critical"] and r["critical"]["breached"]),
        "open_high": sum(1 for r in rows if r["high"]),
        "breach_high": sum(1 for r in rows if r["high"] and r["high"]["breached"]),
        "oldest_crit": max((r["critical"]["age"] for r in rows if r["critical"]), default=0),
    }
    roll["breaches"] = roll["breach_crit"] + roll["breach_high"]
    return {"rows": rows, "roll": roll, "branch": branch,
            "branches": branches, "thresholds": th}
