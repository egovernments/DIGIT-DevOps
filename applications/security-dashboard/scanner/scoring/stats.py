"""Severity aggregation helpers shared by the views."""
from django.db.models import Count

from ..models import Finding, SEVERITY_ORDER

SEV_LABELS = ["CRITICAL", "HIGH", "MEDIUM", "LOW"]


def _blank():
    return {s: 0 for s in SEVERITY_ORDER}


def counts_for(finding_qs):
    """Return {CRITICAL:n, HIGH:n, ...} for a Finding queryset."""
    c = _blank()
    rows = finding_qs.values("severity").annotate(n=Count("id"))
    for r in rows:
        sev = r["severity"] if r["severity"] in c else "UNKNOWN"
        c[sev] += r["n"]
    c["TOTAL"] = sum(c[s] for s in SEVERITY_ORDER)
    return c


def fixable_by(finding_qs, group_field):
    """{group_value: n} — findings that have a fixed version available."""
    rows = finding_qs.exclude(fixed="").values(group_field).annotate(n=Count("id"))
    return {r[group_field]: r["n"] for r in rows}


def counts_by(finding_qs, group_field):
    """Return {group_value: {CRITICAL:n,...,TOTAL:n}} aggregated by a related field."""
    out = {}
    rows = (finding_qs.values(group_field, "severity")
            .annotate(n=Count("id")))
    for r in rows:
        key = r[group_field]
        bucket = out.setdefault(key, _blank())
        sev = r["severity"] if r["severity"] in bucket else "UNKNOWN"
        bucket[sev] += r["n"]
    for key, bucket in out.items():
        bucket["TOTAL"] = sum(bucket[s] for s in SEVERITY_ORDER)
    return out
