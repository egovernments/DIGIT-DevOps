"""Read-only environment introspection.

Pure functions over kubectl-shaped dicts (camelCase), so they unit-test against
fixtures with no live cluster. Each takes a client exposing the read methods of
app.k8s.ClusterClient (list_pods, list_nodes, get_deployment, list_deployments,
list_events, pod_metrics). Every value is a plain fact read from the API; the
diagnosis is deterministic (rule-based), never generated.
"""
import datetime
import re
from collections import Counter

# Container waiting reasons that mean "broken" (not a brief startup state).
_BAD_WAIT = {
    "CrashLoopBackOff", "ImagePullBackOff", "ErrImagePull", "InvalidImageName",
    "CreateContainerError", "CreateContainerConfigError", "RunContainerError",
    "CreateContainerConfigError", "ErrImageNeverPull",
}


# ---------- small helpers ----------

def _container_statuses(pod):
    return pod.get("status", {}).get("containerStatuses") or []


def _pod_ready(pod):
    cs = _container_statuses(pod)
    return bool(cs) and all(c.get("ready") for c in cs)


def _restarts(pod):
    return sum(c.get("restartCount", 0) for c in _container_statuses(pod))


def is_unhealthy(pod):
    """A pod a human would call a problem right now (excludes finished Jobs)."""
    ph = pod.get("status", {}).get("phase", "Unknown")
    if ph == "Succeeded":
        return False
    if ph in ("Pending", "Failed", "Unknown"):
        return True
    cs = _container_statuses(pod)
    if not cs:
        return ph != "Running"
    for c in cs:
        w = (c.get("state") or {}).get("waiting") or {}
        if w.get("reason") in _BAD_WAIT:
            return True
        if not c.get("ready"):
            return True
    return False


def pod_reason(pod):
    """Best single-word reason: waiting reason, else last-terminated, else phase/NotReady."""
    ph = pod.get("status", {}).get("phase", "Unknown")
    for c in _container_statuses(pod):
        w = (c.get("state") or {}).get("waiting") or {}
        if w.get("reason"):
            return w["reason"]
    for c in _container_statuses(pod):
        t = (c.get("lastState") or {}).get("terminated") or {}
        if t.get("reason") and t["reason"] != "Completed":
            return t["reason"]
    if ph == "Running" and not _pod_ready(pod):
        return "NotReady"
    return ph


def _age(ts):
    if not ts:
        return "?"
    try:
        t = datetime.datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return "?"
    secs = (datetime.datetime.now(datetime.timezone.utc) - t).total_seconds()
    for unit, n in (("d", 86400), ("h", 3600), ("m", 60)):
        if secs >= n:
            return f"{int(secs // n)}{unit}"
    return f"{int(secs)}s"


def _node_ready(node):
    for c in node.get("status", {}).get("conditions", []):
        if c.get("type") == "Ready":
            return c.get("status") == "True"
    return False


_CPU_RE = re.compile(r"^(\d+)(n|u|m)?$")


def _cpu_millis(v):
    if not v:
        return 0
    if v.endswith("m"):
        return int(float(v[:-1]))
    if v.endswith("n"):
        return int(int(v[:-1]) / 1_000_000)
    if v.endswith("u"):
        return int(int(v[:-1]) / 1_000)
    return int(float(v) * 1000)


def _mem_mi(v):
    if not v:
        return 0
    units = {"Ki": 1 / 1024, "Mi": 1, "Gi": 1024, "Ti": 1024 * 1024,
             "K": 1000 / 1024 / 1024, "M": 1 / 1.048576, "G": 1000 / 1.048576}
    for u, f in units.items():
        if v.endswith(u):
            return int(float(v[:-len(u)]) * f)
    try:
        return int(int(v) / 1024 / 1024)  # bytes
    except ValueError:
        return 0


def _matches(pod, selector):
    labels = pod.get("metadata", {}).get("labels") or {}
    return all(labels.get(k) == val for k, val in selector.items())


# ---------- capabilities ----------

def env_overview(client):
    pods = client.list_pods()
    nodes = client.list_nodes()
    phases, problem = Counter(), Counter()
    not_ready = 0
    for p in pods:
        ph = p.get("status", {}).get("phase", "Unknown")
        phases[ph] += 1
        if ph == "Running" and not _pod_ready(p):
            not_ready += 1
        if is_unhealthy(p):
            problem[p["metadata"]["namespace"]] += 1
    return {
        "cluster": client.cluster,
        "total": len(pods),
        "phases": dict(phases),
        "running_not_ready": not_ready,
        "unhealthy": sum(problem.values()),
        "namespaces": len({p["metadata"]["namespace"] for p in pods}),
        "nodes_total": len(nodes),
        "nodes_ready": sum(1 for n in nodes if _node_ready(n)),
        "problem_namespaces": problem.most_common(5),
    }


def list_unhealthy(client, namespace=None):
    out = []
    for p in client.list_pods(namespace):
        if not is_unhealthy(p):
            continue
        md = p["metadata"]
        out.append({
            "namespace": md["namespace"],
            "name": md["name"],
            "reason": pod_reason(p),
            "restarts": _restarts(p),
            "age": _age(md.get("creationTimestamp")),
            "node": (p.get("spec") or {}).get("nodeName"),
        })
    out.sort(key=lambda r: (-r["restarts"], r["namespace"], r["name"]))
    return out


def _find_deployment(client, name, namespace):
    if namespace:
        try:
            return client.get_deployment(name, namespace)
        except Exception:  # noqa: BLE001
            return None
    matches = [d for d in client.list_deployments() if d["metadata"]["name"] == name]
    return matches[0] if len(matches) == 1 else (matches[0] if matches else None)


def _sum_pod_metrics(client, namespace, pod_names):
    cpu = mem = 0
    have = False
    names = set(pod_names)
    for m in client.pod_metrics(namespace):
        if m.get("metadata", {}).get("name") not in names:
            continue
        have = True
        for c in m.get("containers", []):
            u = c.get("usage", {})
            cpu += _cpu_millis(u.get("cpu"))
            mem += _mem_mi(u.get("memory"))
    return {"cpu_m": cpu, "mem_mi": mem, "available": have}


def service_detail(client, name, namespace=None):
    dep = _find_deployment(client, name, namespace)
    if not dep:
        return {"found": False, "cluster": client.cluster, "name": name}
    md, spec, status = dep["metadata"], dep["spec"], dep.get("status", {})
    ns = md["namespace"]
    selector = (spec.get("selector") or {}).get("matchLabels") or {}
    pods = [p for p in client.list_pods(ns) if _matches(p, selector)]
    container = spec["template"]["spec"]["containers"][0]
    res = container.get("resources") or {}
    last_term = None
    for p in pods:
        for c in _container_statuses(p):
            t = (c.get("lastState") or {}).get("terminated") or {}
            if t.get("reason"):
                last_term = {"reason": t["reason"], "exitCode": t.get("exitCode")}
    metrics = _sum_pod_metrics(client, ns, [p["metadata"]["name"] for p in pods])
    warnings = [
        e.get("message", "")[:160]
        for e in client.list_events(ns, name)
        if e.get("type") == "Warning"
    ][:5]
    detail = {
        "found": True,
        "cluster": client.cluster,
        "namespace": ns,
        "name": md["name"],
        "image": container.get("image"),
        "replicas_desired": spec.get("replicas", 0),
        "replicas_ready": status.get("readyReplicas", 0) or 0,
        "replicas_available": status.get("availableReplicas", 0) or 0,
        "requests": res.get("requests") or {},
        "limits": res.get("limits") or {},
        "cpu_m": metrics["cpu_m"],
        "mem_mi": metrics["mem_mi"],
        "metrics_available": metrics["available"],
        "restarts": sum(_restarts(p) for p in pods),
        "last_terminated": last_term,
        "warnings": warnings,
        "pods": [{
            "name": p["metadata"]["name"], "reason": pod_reason(p),
            "ready": _pod_ready(p), "restarts": _restarts(p),
        } for p in pods],
    }
    detail["diagnosis"] = _diagnose(detail)
    return detail


def _diagnose(d):
    """Deterministic, grounded one-liner from the facts already collected."""
    desired, ready = d["replicas_desired"], d["replicas_ready"]
    reasons = {p["reason"] for p in d["pods"]}
    lim_mem = d["limits"].get("memory")
    if d["last_terminated"] and d["last_terminated"]["reason"] == "OOMKilled":
        tail = f" (limit {lim_mem}, peak ~{d['mem_mi']}Mi)" if lim_mem else ""
        return f"OOMKilled x{d['restarts']} — raise the memory limit{tail}."
    if "CrashLoopBackOff" in reasons:
        ec = (d["last_terminated"] or {}).get("exitCode")
        return (f"CrashLoopBackOff ({d['restarts']} restarts"
                + (f", last exit {ec}" if ec is not None else "") + ") — check the logs.")
    if reasons & {"ImagePullBackOff", "ErrImagePull", "InvalidImageName"}:
        return f"Image pull failing for `{d['image']}` — bad tag or missing pull secret."
    if any("probe" in w.lower() for w in d["warnings"]):
        return f"Probe failing — {ready}/{desired} ready; see events."
    if desired and ready < desired:
        return f"Only {ready}/{desired} replicas ready."
    if d["restarts"] > 0:
        return f"Healthy now ({ready}/{desired} ready) but {d['restarts']} restarts seen."
    return f"Healthy — {ready}/{desired} ready, no restarts."
