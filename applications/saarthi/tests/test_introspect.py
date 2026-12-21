"""Unit tests for the read-only introspection logic (no live cluster needed).

Run: `python -m tests.test_introspect` from applications/saarthi/ (plain asserts,
no pytest dependency). A FakeClient feeds kubectl-shaped fixtures to the pure
functions in app.capabilities.introspect.
"""
import sys

from app.capabilities import introspect as I


def _pod(ns, name, phase="Running", ready=True, reason=None, restarts=0,
         last_term=None, labels=None):
    cs = [{
        "ready": ready,
        "restartCount": restarts,
        "state": {"waiting": {"reason": reason}} if reason else {"running": {}},
        "lastState": {"terminated": last_term} if last_term else {},
    }]
    return {
        "metadata": {"namespace": ns, "name": name, "labels": labels or {},
                     "creationTimestamp": "2026-12-20T00:00:00Z"},
        "spec": {"nodeName": "node-1"},
        "status": {"phase": phase, "containerStatuses": cs},
    }


FIXTURE = [
    _pod("core", "healthy-abc", labels={"app": "healthy"}),
    _pod("core", "crash-xyz", phase="Running", ready=False, reason="CrashLoopBackOff",
         restarts=42, last_term={"reason": "Error", "exitCode": 1}),
    _pod("web", "oom-1", phase="Running", ready=False, reason="CrashLoopBackOff",
         restarts=47, last_term={"reason": "OOMKilled", "exitCode": 137},
         labels={"app": "oom"}),
    _pod("web", "pull-1", phase="Pending", ready=False, reason="ImagePullBackOff"),
    _pod("batch", "job-done", phase="Succeeded", ready=False),  # finished Job: NOT unhealthy
]

DEPLOYMENTS = {
    ("oom", "web"): {
        "metadata": {"namespace": "web", "name": "oom"},
        "spec": {"replicas": 1, "selector": {"matchLabels": {"app": "oom"}},
                 "template": {"spec": {"containers": [{
                     "image": "acme/oom:1.2",
                     "resources": {"requests": {"memory": "256Mi"},
                                   "limits": {"memory": "256Mi"}}}]}}},
        "status": {"readyReplicas": 0, "availableReplicas": 0},
    },
    ("healthy", "core"): {
        "metadata": {"namespace": "core", "name": "healthy"},
        "spec": {"replicas": 1, "selector": {"matchLabels": {"app": "healthy"}},
                 "template": {"spec": {"containers": [{
                     "image": "acme/healthy:9",
                     "resources": {"requests": {"cpu": "50m"}}}]}}},
        "status": {"readyReplicas": 1, "availableReplicas": 1},
    },
}


class FakeClient:
    cluster = "test-cluster"

    def list_pods(self, namespace=None):
        return [p for p in FIXTURE if namespace in (None, p["metadata"]["namespace"])]

    def list_nodes(self):
        return [{"status": {"conditions": [{"type": "Ready", "status": "True"}]}}]

    def get_deployment(self, name, namespace):
        return DEPLOYMENTS[(name, namespace)]

    def list_deployments(self, namespace=None):
        return list(DEPLOYMENTS.values())

    def list_events(self, namespace, name=None):
        return []

    def pod_metrics(self, namespace=None):
        return []


def test_env_overview():
    ov = I.env_overview(FakeClient())
    assert ov["total"] == 5, ov
    assert ov["phases"] == {"Running": 3, "Pending": 1, "Succeeded": 1}, ov
    # 3 problems (crash, oom, pull) -- the finished Job is NOT counted.
    assert ov["unhealthy"] == 3, ov
    assert ov["running_not_ready"] == 2, ov
    assert ov["nodes_ready"] == 1 and ov["nodes_total"] == 1


def test_list_unhealthy_excludes_succeeded_and_sorts():
    rows = I.list_unhealthy(FakeClient())
    names = [r["name"] for r in rows]
    assert "job-done" not in names, "finished Job must not be flagged"
    assert len(rows) == 3, rows
    assert rows[0]["name"] == "oom-1" and rows[0]["restarts"] == 47  # most restarts first
    reasons = {r["name"]: r["reason"] for r in rows}
    assert reasons["pull-1"] == "ImagePullBackOff"
    assert reasons["crash-xyz"] == "CrashLoopBackOff"


def test_service_detail_oom_diagnosis():
    d = I.service_detail(FakeClient(), "oom", "web")
    assert d["found"] and d["replicas_ready"] == 0
    assert d["last_terminated"] == {"reason": "OOMKilled", "exitCode": 137}
    assert "OOMKilled" in d["diagnosis"] and "memory" in d["diagnosis"], d["diagnosis"]


def test_service_detail_healthy():
    d = I.service_detail(FakeClient(), "healthy", "core")
    assert d["found"] and d["diagnosis"].startswith("Healthy"), d["diagnosis"]


def test_service_not_found():
    d = I.service_detail(FakeClient(), "nope", "core")
    assert d["found"] is False


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"\n{len(tests)} passed")
    sys.exit(0)
