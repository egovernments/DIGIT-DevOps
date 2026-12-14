"""Ingest Kubescape posture (configuration + image CVEs) for one cluster.

Native reimplementation of the DIGIT security-dashboard collector's Kubescape
half (helm-charts charts/digit3/security/dashboard/files/collect.py), kept
faithful to its scoring so the compliance number equals the reference exactly.
Every figure comes from live cluster reads plus the official CIS framework file;
nothing is estimated.

Two behaviours are carried over verbatim, both verified against unified-dev:

  * The aggregated API (spdx.softwarecomposition.kubescape.io) ZEROES the spec
    on LIST. So every control count comes from a per-object GET, which is why
    there is a thread pool rather than one tidy list call.
  * Nothing in the cluster stores a compliance score. score() reimplements the
    upstream kubescape/opa-utils formula: a control scores 100 if it has zero
    failures, else passed/total*100. The headline is the control-weighted mean
    over the CIS workload section (section 5); the plain mean over all controls
    is kept only as context.

Transport is chosen automatically:
  * in-cluster -> API server with the pod ServiceAccount token (needs the
    read-only RBAC in the dashboard chart's rbac.yaml)
  * local/dev  -> a base URL (a kubectl proxy), passed in by the poll command
"""
import collections
import concurrent.futures as cf
import os

from django.db import transaction

from ..models import ClusterPosture, ConfigControl, ImageVuln

API = "/apis/spdx.softwarecomposition.kubescape.io/v1beta1"
SA_DIR = "/var/run/secrets/kubernetes.io/serviceaccount"


class NotOnboarded(Exception):
    """Cluster reachable but Kubescape storage API absent (operator not installed)."""
REGO = "https://github.com/kubescape/regolibrary/releases/latest/download"
SEV = ["critical", "high", "medium", "low"]
WORKLOAD_SECTIONS = {"5"}          # CIS section 5 "Policies" = workload config
MIN_COVERAGE = 0.5
TOP_IMAGES = 150


class Client:
    """Minimal read client for one cluster's API server or a kubectl proxy."""

    def __init__(self, base, token=None, ca=None):
        import requests
        from requests.adapters import HTTPAdapter
        self.base = base.rstrip("/")
        self.s = requests.Session()
        self.s.mount(self.base, HTTPAdapter(pool_connections=4, pool_maxsize=32))
        if token:
            self.s.headers["Authorization"] = f"Bearer {token}"
        self.verify = ca if ca else False

    def get(self, path, timeout=90):
        r = self.s.get(self.base + path, timeout=timeout, verify=self.verify)
        r.raise_for_status()
        return r.json()

    def tryget(self, path, timeout=90):
        try:
            return self.get(path, timeout)
        except Exception:
            return None


def make_client(base=None, token=None, ca=None):
    """Remote API (base + bearer token + CA) when given, else a kubectl-proxy
    base (no auth), else the in-cluster API with the pod SA token."""
    if base:
        return Client(base, token=token, ca=ca)
    host = os.environ["KUBERNETES_SERVICE_HOST"]
    port = os.environ.get("KUBERNETES_SERVICE_PORT", "443")
    token = open(f"{SA_DIR}/token").read().strip()
    return Client(f"https://{host}:{port}", token=token, ca=f"{SA_DIR}/ca.crt")


def _download(url, timeout=60):
    """requests carries certifi, so it reaches GitHub where stdlib urllib cannot."""
    import requests
    r = requests.get(url, timeout=timeout)
    r.raise_for_status()
    return r.json()


def control_library(log):
    """Control names, descriptions and remediations from upstream (not invented).

    If the download fails the page degrades to bare control IDs, which is the
    honest failure rather than guessing at names.
    """
    try:
        return {c["controlID"]: c for c in _download(f"{REGO}/controls")}
    except Exception as e:
        log(f"  WARNING: control library unavailable ({e}); controls show IDs only")
        return {}


def framework(framework_id, log):
    """The CIS benchmark's own section tree, downloaded rather than hard-coded.

    Returns (meta, {controlID: (sectionID, sectionName)}, {controlID: name}).
    Degrades to empty, dropping the framework split but leaving the rest intact.
    """
    try:
        f = _download(f"{REGO}/{framework_id}")
    except Exception as e:
        log(f"  WARNING: framework {framework_id} unavailable ({e}); no framework score")
        return None, {}, {}
    sections, order = {}, []

    def walk(node, top=None, topname=None):
        for key, v in (node or {}).items():
            if not isinstance(v, dict):
                continue
            t, tn = (top, topname) if top else (key, v.get("name", key))
            if not top:
                order.append((t, tn))
            for cid in (v.get("controlsIDs") or []):
                sections[cid] = (t, tn)
            walk(v.get("subSections"), t, tn)

    walk(f.get("subSections"))
    names = {c["controlID"]: c.get("name", "") for c in (f.get("controls") or [])}
    meta = {"id": f.get("name") or framework_id, "order": [t for t, _ in order],
            "sectionNames": dict(order)}
    return meta, sections, names


def score(tally):
    """Upstream kubescape compliance score. See module docstring."""
    scores = {}
    for cid, t in tally.items():
        allr = t["passed"] + t["failed"] + t["other"]
        scores[cid] = 100.0 if t["failed"] == 0 else (
            round(t["passed"] / allr * 100.0, 4) if allr else 0.0)
    return scores


def _roll(scores, sections, scope_is_workload):
    """Control-weighted score over one half of the framework."""
    sel = [cid for cid, (sid, _) in sections.items()
           if cid in scores and (sid in WORKLOAD_SECTIONS) == scope_is_workload]
    covered = len(sel)
    total = sum(1 for _, (sid, _) in sections.items()
                if (sid in WORKLOAD_SECTIONS) == scope_is_workload)
    enough = covered >= total * MIN_COVERAGE and covered > 0
    val = round(sum(scores[cid] for cid in sel) / covered, 2) if enough else None
    return val, covered, total


def reconcile_kubescape(cluster, base=None, token=None, ca=None,
                        framework_id="cis-v1.12.0", log=lambda *a: None):
    """Collect Kubescape posture for one cluster and replace its stored rows.

    Returns the ClusterPosture row. Raises on transport failure so the caller
    records the cluster as unreachable rather than as clean; raises NotOnboarded
    when the cluster is reachable but has no Kubescape storage API.
    """
    client = make_client(base, token=token, ca=ca)
    if client.tryget(API) is None:
        raise NotOnboarded("Kubescape storage API not present")
    lib = control_library(log)
    meta, sections, fwnames = framework(framework_id, log)

    # --- configuration controls (per-workload, per-object GET) ---
    idx = client.get(f"{API}/workloadconfigurationscansummaries")
    items = idx.get("items", [])
    log(f"  {cluster}: {len(items)} workload scan summaries")

    def wl_one(it):
        m = it["metadata"]
        return client.tryget(
            f"{API}/namespaces/{m['namespace']}/workloadconfigurationscansummaries/{m['name']}")

    tally = collections.defaultdict(lambda: {"passed": 0, "failed": 0, "other": 0})
    sevs, nss = {}, collections.defaultdict(set)
    nworkloads = 0
    with cf.ThreadPoolExecutor(max_workers=24) as ex:
        for o in ex.map(wl_one, items):
            if not o:
                continue
            nworkloads += 1
            L = o["metadata"].get("labels", {}) or {}
            ns = L.get("kubescape.io/workload-namespace", "?")
            for cid, ctl in ((o.get("spec") or {}).get("controls") or {}).items():
                st = (ctl.get("status") or {}).get("status")
                t = tally[cid]
                t["passed" if st == "passed" else "failed" if st == "failed" else "other"] += 1
                if st == "failed":
                    sevs[cid] = ((ctl.get("severity") or {}).get("severity") or "?").lower()
                    nss[cid].add(ns)

    scores = score(tally)
    all_mean = round(sum(scores.values()) / len(scores), 2) if scores else None
    wscore, wcov, wtot = _roll(scores, sections, True) if meta else (None, 0, 0)
    iscore, icov, itot = _roll(scores, sections, False) if meta else (None, 0, 0)
    headline = wscore if wscore is not None else all_mean

    control_rows, fail_sev = [], collections.Counter()
    for cid, t in tally.items():
        allr = t["passed"] + t["failed"] + t["other"]
        lm = lib.get(cid, {})
        sv = sevs.get(cid) or (("high" if (lm.get("baseScore") or 0) >= 7 else "medium"))
        if t["failed"]:
            fail_sev[sv if sv in SEV else "medium"] += 1
        control_rows.append(ConfigControl(
            cluster=cluster, control_id=cid,
            name=fwnames.get(cid) or lm.get("name") or "",
            section=sections.get(cid, ("", ""))[0],
            severity=sv, passed=t["passed"], failed=t["failed"],
            skipped=t["other"], total=allr, score=round(scores.get(cid, 0.0), 2),
            namespaces=len(nss.get(cid, ())),
            description=(lm.get("description") or "")[:600],
            remediation=(lm.get("remediation") or "")[:800]))
    failing = sum(1 for t in tally.values() if t["failed"])

    # --- image CVEs (per-workload manifest summaries, aggregated by image) ---
    cve = _collect_cve(client, cluster, log)

    with transaction.atomic():
        ConfigControl.objects.filter(cluster=cluster).delete()
        ConfigControl.objects.bulk_create(control_rows, batch_size=500)
        ImageVuln.objects.filter(cluster=cluster).delete()
        ImageVuln.objects.bulk_create(cve["rows"], batch_size=500)
        p, _ = ClusterPosture.objects.get_or_create(cluster=cluster)
        p.reachable, p.reason = True, ""
        p.framework_id = meta["id"] if meta else ""
        p.compliance_score = headline
        p.all_controls_mean = all_mean
        p.workload_total, p.workload_covered = wtot, wcov
        p.infra_score, p.infra_total, p.infra_covered = iscore, itot, icov
        p.controls_evaluated = len(scores)
        p.controls_failing = failing
        p.workloads_scanned = nworkloads
        p.fail_critical = fail_sev["critical"]
        p.fail_high = fail_sev["high"]
        p.fail_medium = fail_sev["medium"]
        p.fail_low = fail_sev["low"]
        p.cve_critical = cve["totals"]["critical"]
        p.cve_high = cve["totals"]["high"]
        p.cve_medium = cve["totals"]["medium"]
        p.cve_low = cve["totals"]["low"]
        p.cve_critical_unique = cve["unique"]["critical"]
        p.cve_high_unique = cve["unique"]["high"]
        p.cve_images = cve["images"]
        p.cve_workloads = cve["workloads"]
        p.save()

    log(f"  {cluster}: compliance {headline}% (CIS workload {wcov}/{wtot}), "
        f"{failing} failing controls, {cve['images']} images, "
        f"{cve['unique']['critical']} unique critical CVEs")
    return p


def _collect_cve(client, cluster, log):
    """CVE counts per image from the cheap per-workload manifest summaries.

    totals = exposure (summed over every running container); unique = work
    (summed over distinct images, counts taken once). The page leads with
    unique, the number you can drive to zero by rebuilding images.
    """
    out = {"rows": [], "totals": {k: 0 for k in SEV}, "unique": {k: 0 for k in SEV},
           "images": 0, "workloads": 0}
    idx = client.tryget(f"{API}/vulnerabilitymanifestsummaries")
    if idx is None:
        log(f"  {cluster}: image CVEs not collected (vulnerabilitymanifestsummaries unreadable)")
        return out
    items = idx.get("items", [])

    def one(it):
        m = it["metadata"]
        return m, client.tryget(
            f"{API}/namespaces/{m['namespace']}/vulnerabilitymanifestsummaries/{m['name']}")

    images = {}
    nworkloads = 0
    with cf.ThreadPoolExecutor(max_workers=16) as ex:
        for m, d in ex.map(one, items):
            if not d:
                continue
            nworkloads += 1
            L = m.get("labels", {}) or {}
            A = (d["metadata"].get("annotations") or {}) or (m.get("annotations") or {})
            sev = (d.get("spec") or {}).get("severities") or {}
            counts = {k: (sev.get(k) or {}).get("all", 0) or 0 for k in SEV}
            img = A.get("kubescape.io/image-tag") or L.get("kubescape.io/image-name", "?")
            ns = L.get("kubescape.io/workload-namespace", "?")
            for k in SEV:
                out["totals"][k] += counts[k]
            e = images.setdefault(img, {"image": img, "workloads": 0,
                                        "namespaces": set(), **{k: 0 for k in SEV}})
            for k in SEV:              # per-image, taken once not summed
                e[k] = max(e[k], counts[k])
            e["workloads"] += 1
            e["namespaces"].add(ns)

    allimg = sorted(images.values(), key=lambda r: (-r["critical"], -r["high"], r["image"]))
    for e in allimg:
        for k in SEV:
            out["unique"][k] += e[k]
    out["images"] = len(images)
    out["workloads"] = nworkloads
    out["rows"] = [ImageVuln(
        cluster=cluster, image=e["image"][:500], workloads=e["workloads"],
        namespaces=len(e["namespaces"]), critical=e["critical"], high=e["high"],
        medium=e["medium"], low=e["low"]) for e in allimg[:TOP_IMAGES]]
    return out
