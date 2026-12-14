"""Ingest Kyverno policy violations from the cluster's PolicyReport CRDs.

Kyverno writes a PolicyReport (wgpolicyk8s.io/v1alpha2) per workload; each
report's `.results[]` are the per-policy pass/fail checks and `.scope` names the
workload. This reads them two ways, choosing automatically:

  * in-cluster  -> the Kubernetes API with the pod's ServiceAccount token
                   (needs RBAC: list policyreports.wgpolicyk8s.io cluster-wide)
  * local / dev -> `kubectl get policyreports.wgpolicyk8s.io -A -o json`
                   (handles AKS/EKS exec auth that a raw token cannot)

Only violations (fail/warn/error) are stored, as the current cluster snapshot:
each poll replaces the previous one. Passing checks are kept only as a count.
"""
import json
import os
import subprocess

from django.db import transaction
from django.utils import timezone

from ..models import PolicyFinding, PolicyScan

GROUP, VERSION, PLURAL = "wgpolicyk8s.io", "v1alpha2", "policyreports"
VIOLATION_RESULTS = ("fail", "warn", "error")
SA_DIR = "/var/run/secrets/kubernetes.io/serviceaccount"


def _incluster_reports():
    import requests
    host = os.environ["KUBERNETES_SERVICE_HOST"]
    port = os.environ.get("KUBERNETES_SERVICE_PORT", "443")
    token = open(f"{SA_DIR}/token").read().strip()
    url = f"https://{host}:{port}/apis/{GROUP}/{VERSION}/{PLURAL}"
    r = requests.get(url, headers={"Authorization": f"Bearer {token}"},
                     verify=f"{SA_DIR}/ca.crt", timeout=90)
    r.raise_for_status()
    return r.json()


def _kubectl_reports(kubeconfig=None):
    env = dict(os.environ)
    if kubeconfig:
        env["KUBECONFIG"] = kubeconfig
    out = subprocess.run(
        ["kubectl", "get", f"{PLURAL}.{GROUP}", "-A", "-o", "json"],
        capture_output=True, text=True, env=env, timeout=180)
    if out.returncode != 0:
        raise RuntimeError((out.stderr or "kubectl failed").strip()[:400])
    return json.loads(out.stdout)


def _remote_reports(server, token, ca):
    """A remote cluster's PolicyReports over its API with a bearer token."""
    import requests
    url = f"{server.rstrip('/')}/apis/{GROUP}/{VERSION}/{PLURAL}"
    r = requests.get(url, headers={"Authorization": f"Bearer {token}"},
                     verify=(ca or False), timeout=90)
    r.raise_for_status()
    return r.json()


def load_reports(kubeconfig=None):
    if os.path.exists(f"{SA_DIR}/token"):
        return _incluster_reports()
    return _kubectl_reports(kubeconfig)


def reconcile_policies(cluster="unified-dev", kubeconfig=None,
                       server=None, token=None, ca=None,
                       keep=VIOLATION_RESULTS, log=lambda *a: None):
    """Replace the cluster's policy findings from live PolicyReports. Returns count."""
    data = _remote_reports(server, token, ca) if server else load_reports(kubeconfig)
    items = data.get("items", []) or []
    pass_c = fail_c = warn_c = err_c = 0
    namespaces = set()
    rows = []
    for rep in items:
        summary = rep.get("summary") or {}
        pass_c += int(summary.get("pass") or 0)
        fail_c += int(summary.get("fail") or 0)
        warn_c += int(summary.get("warn") or 0)
        err_c += int(summary.get("error") or 0)
        scope = rep.get("scope") or {}
        rep_ns = (rep.get("metadata") or {}).get("namespace", "")
        ns = scope.get("namespace") or rep_ns
        if ns:
            namespaces.add(ns)
        for res in (rep.get("results") or []):
            if res.get("result") not in keep:
                continue
            rows.append(PolicyFinding(
                cluster=cluster, namespace=ns,
                resource_kind=scope.get("kind", ""),
                resource_name=scope.get("name", ""),
                policy=res.get("policy", ""), rule=res.get("rule", ""),
                category=res.get("category", ""),
                severity=(res.get("severity") or "medium").upper(),
                result=res.get("result", "fail"),
                source=res.get("source", ""),
                message=(res.get("message", "") or "")[:2000]))

    with transaction.atomic():
        PolicyFinding.objects.filter(cluster=cluster).delete()
        PolicyFinding.objects.bulk_create(rows, batch_size=500)
        scan, _ = PolicyScan.objects.get_or_create(cluster=cluster)
        scan.pass_count, scan.fail_count = pass_c, fail_c
        scan.warn_count, scan.error_count = warn_c, err_c
        scan.reports, scan.namespaces = len(items), len(namespaces)
        scan.save()

    log(f"  {cluster}: {len(rows)} violations across {len(namespaces)} namespaces "
        f"({len(items)} reports, {pass_c} passing checks)")
    return len(rows)
