"""Reconcile scan history from the private security-reports Azure Blob store.

The reusable-build engine writes, per scan, a canonical ingest JSON to a private
blob container (durable source of record, independent of this service and of the
cluster's uptime):

  reports/<yyyy>/<mm>/<dd>/<repo>/<run-id>/<service>/ingest-code.json
  reports/<yyyy>/<mm>/<dd>/<repo>/<run-id>/<service>/ingest-image.json

Each object is the same payload the live POST ingest accepts:
  {organization, repository, service, kind, branch, gate, run_id, pipeline,
   score, scanned_at?, report:(trivy json | {findings:[...]})}

This module lists those objects (authenticated with the storage account key, or
a read-only SAS as a fallback) and upserts them,
so a build that ran while the dashboard was down (unified-dev stops out of hours)
is picked up on the next poll. Idempotent: the current Scan keys on
(service, kind, branch) and the trend ScanSnapshot keys on (service, branch,
build_id), so re-reading the same object is a no-op. Blob names are date-first,
so lexical order is chronological and the newest build ends up as the current
scan. Only tracked branches (settings.BRANCHES) are stored; up to RETENTION_DAYS
(~1 year, matching the blob store's 365-day lifecycle) of build history is
retained per (service, branch).
"""
import json
import xml.etree.ElementTree as ET
from datetime import timedelta
from urllib.parse import quote

import requests
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from ..scoring import compute_gate_passed
from .ingest import parse_report
from ..models import Finding, Organization, Repository, Scan, ScanSnapshot, Service
from ..scoring import counts_for

RETENTION_DAYS = int(getattr(settings, "RETENTION_DAYS", 365))  # ~1 year
TIMEOUT = 30


# --- blob access ---------------------------------------------------------------

def _blob_base():
    return getattr(settings, "REPORT_BLOB_BASE", "").rstrip("/")


def _blob_sas():
    return getattr(settings, "REPORT_BLOB_READ_SAS", "")


def _container_client():
    """azure-storage-blob ContainerClient authenticated with the storage account
    key (REPORT_BLOB_ACCOUNT + REPORT_BLOB_KEY). Returns None when no key is set,
    in which case the read-SAS REST fallback below is used instead."""
    account = getattr(settings, "REPORT_BLOB_ACCOUNT", "")
    key = getattr(settings, "REPORT_BLOB_KEY", "")
    if not (account and key):
        return None
    container = getattr(settings, "REPORT_BLOB_CONTAINER", "reports")
    from azure.storage.blob import ContainerClient
    return ContainerClient(
        account_url=f"https://{account}.blob.core.windows.net",
        container_name=container, credential=key)


def list_blobs(prefix=""):
    """List blob names under the reports container. [] on any error. Prefers the
    account-key SDK; falls back to the read-SAS REST listing (paginated)."""
    cc = _container_client()
    if cc is not None:
        from azure.core.exceptions import AzureError
        try:
            with cc:
                return [b.name for b in cc.list_blobs(name_starts_with=prefix)]
        except AzureError:
            return []
    base, sas = _blob_base(), _blob_sas()
    if not (base and sas):
        return []
    names, marker = [], ""
    while True:
        url = f"{base}?restype=container&comp=list&prefix={quote(prefix)}"
        if marker:
            url += f"&marker={quote(marker)}"
        url += f"&{sas}"
        try:
            r = requests.get(url, timeout=TIMEOUT)
        except requests.RequestException:
            break
        if r.status_code != 200:
            break
        try:
            root = ET.fromstring(r.text)
        except ET.ParseError:
            break
        names.extend(n.text for n in root.iterfind(".//Blob/Name") if n.text)
        marker = (root.findtext("NextMarker") or "").strip()
        if not marker:
            break
    return names


def get_blob_json(name):
    """Download one blob and parse it as JSON. None on any error. Prefers the
    account-key SDK; falls back to the read-SAS REST GET."""
    cc = _container_client()
    if cc is not None:
        from azure.core.exceptions import AzureError
        try:
            with cc:
                data = cc.download_blob(name).readall()
            return json.loads(data)
        except (AzureError, ValueError):
            return None
    base, sas = _blob_base(), _blob_sas()
    try:
        r = requests.get(f"{base}/{quote(name)}?{sas}", timeout=TIMEOUT)
    except requests.RequestException:
        return None
    if r.status_code != 200:
        return None
    try:
        return r.json()
    except ValueError:
        return None


# --- retention + ingest --------------------------------------------------------

def prune_snapshots(service, branch, days=RETENTION_DAYS):
    """Drop snapshots older than `days` for (service, branch) — 1-year window."""
    cutoff = timezone.now() - timedelta(days=days)
    ScanSnapshot.objects.filter(
        service=service, branch=branch, created_at__lt=cutoff).delete()


@transaction.atomic
def apply_ingest(d, at=None, alert=False):
    """Upsert one canonical scan payload into the models.

    Shared by the live POST API (scanner.api.ingest) and the blob poller. `at`
    pins the trend-snapshot time to a historical build time (backfill / replay);
    None uses now. `alert=True` (live POST only) fires a new-critical webhook
    after commit; the blob poller leaves it False so a historical backfill does
    not replay stale alerts. Idempotent on (service, kind, branch) and
    (service, branch, build_id). Returns a summary dict, or None if the payload
    is missing required fields.
    """
    org_name = (d.get("organization") or "").strip()
    repo_name = (d.get("repository") or "").strip()
    svc_name = (d.get("service") or "").strip()
    kind = (d.get("kind") or "").strip().lower()
    branch = (d.get("branch") or "master").strip()
    if not (org_name and repo_name and svc_name and kind in ("code", "image")):
        return None

    findings = parse_report(d.get("report") or {})
    gate = (d.get("gate") or "").strip().lower()
    gate_passed = gate == "pass" if gate in ("pass", "fail") else compute_gate_passed(findings)
    try:
        score = int(d["score"]) if d.get("score") is not None else None
    except (TypeError, ValueError):
        score = None
    try:
        score_pct = float(d["score_pct"]) if d.get("score_pct") is not None else None
    except (TypeError, ValueError):
        score_pct = None
    now = timezone.now()
    ts = at or now

    org, _ = Organization.objects.get_or_create(name=org_name)
    repo, _ = Repository.objects.get_or_create(organization=org, name=repo_name)
    repo.status = "live"
    if d.get("pipeline"):
        repo.pipeline = d["pipeline"]
    repo.last_scan = ts
    repo.save()

    svc, _ = Service.objects.get_or_create(repository=repo, name=svc_name)
    svc.last_scan = ts
    svc.save()

    scan, _ = Scan.objects.get_or_create(service=svc, kind=kind, branch=branch)
    scan.run_id = d.get("run_id", "") or scan.run_id
    scan.gate_passed = gate_passed
    scan.score = score
    scan.score_pct = score_pct
    scan.save()
    # New-critical detection: compare this scan's prior critical findings with the
    # incoming set before replacing them (identity = vuln_id + pkg + target).
    prev_crit = {(f.vuln_id, f.pkg, f.target)
                 for f in scan.findings.filter(severity="CRITICAL")}
    scan.findings.all().delete()
    Finding.objects.bulk_create([Finding(scan=scan, **f) for f in findings])
    new_crit = [f for f in findings if f["severity"] == "CRITICAL"
                and (f["vuln_id"], f["pkg"], f["target"]) not in prev_crit]
    if alert and new_crit and getattr(settings, "ALERT_WEBHOOK_URL", ""):
        from .alerts import notify_new_criticals
        alert_ctx = {"organization": org_name, "repository": repo_name,
                     "service": svc_name, "kind": kind, "branch": branch,
                     "run_id": d.get("run_id", "") or ""}
        transaction.on_commit(lambda: notify_new_criticals(alert_ctx, new_crit))

    # Trend point: one row per build, updated by both the code & image payloads.
    build_id = (d.get("run_id") or ts.strftime("%Y%m%d%H")).strip()
    c = counts_for(Finding.objects.filter(scan__service=svc, scan__branch=branch))
    snap, created = ScanSnapshot.objects.get_or_create(
        service=svc, branch=branch, build_id=build_id)
    if kind == "code":
        snap.code_score = score
    else:
        snap.image_score = score
    snap.critical, snap.high = c.get("CRITICAL", 0), c.get("HIGH", 0)
    snap.medium, snap.low = c.get("MEDIUM", 0), c.get("LOW", 0)
    snap.total = c.get("TOTAL", 0)
    snap.save()
    if at and created:  # pin the trend point to the real build time
        ScanSnapshot.objects.filter(pk=snap.pk).update(created_at=at)
    prune_snapshots(svc, branch)

    return {"organization": org_name, "repository": repo_name, "service": svc_name,
            "kind": kind, "branch": branch, "gate": "pass" if gate_passed else "fail",
            "findings_ingested": len(findings)}


# --- reconcile -----------------------------------------------------------------

def reconcile_from_blob(repos=None, days=RETENTION_DAYS, log=lambda *a: None):
    """Ingest new scan objects from the blob store. `repos` (set of names) limits
    to those repos; None = all. Returns (services, scans ingested)."""
    branches = set(settings.BRANCHES)
    cutoff = timezone.now() - timedelta(days=days)
    names = [n for n in list_blobs()
             if n.endswith("ingest-code.json") or n.endswith("ingest-image.json")]
    names.sort()  # date-first path -> chronological; newest build wins as current
    svcs, n = set(), 0
    for name in names:
        segs = name.split("/")  # yyyy/mm/dd/<repo>/<run-id>/<service>/ingest-*.json
        if len(segs) < 7:
            continue
        if repos is not None and segs[3] not in repos:
            continue
        payload = get_blob_json(name)
        if not payload:
            continue
        if (payload.get("branch") or "master") not in branches:
            continue
        at = parse_datetime(payload.get("scanned_at") or "")
        if at and at < cutoff:  # older than retention window; snapshot would prune anyway
            continue
        res = apply_ingest(payload, at=at)
        if res:
            n += 1
            svcs.add((res["repository"], res["service"]))
    log(f"  blob reconcile: {len(svcs)} services, {n} scans ingested")
    return len(svcs), n


def reconcile_repo(org_name, repo_name, branches=None, days=RETENTION_DAYS, log=lambda *a: None):
    """Reconcile a single repo from the blob store (thin wrapper). Returns (services, scans)."""
    s, n = reconcile_from_blob(repos={repo_name}, days=days, log=log)
    log(f"  {org_name}/{repo_name}: {s} services, {n} scans")
    return s, n


def resolve_estate():
    """Resolve settings.ESTATE_REPOS entries to (org, name) pairs."""
    out = []
    default_org = settings.ESTATE_DEFAULT_ORG
    for item in settings.ESTATE_REPOS:
        s = item.strip()
        if not s:
            continue
        if s.startswith("http"):
            parts = s.rstrip("/").split("/")
            out.append((parts[-2], parts[-1]))
        elif "/" in s:
            org, name = s.split("/", 1)
            out.append((org, name))
        else:
            out.append((default_org, s))
    return out
