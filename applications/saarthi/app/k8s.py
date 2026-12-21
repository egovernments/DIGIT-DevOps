"""Read-only Kubernetes access for Saarthi's introspection capabilities.

One ClusterClient per environment, cached. The cluster Saarthi runs in
(config.SELF_CLUSTER) uses the in-cluster ServiceAccount; every other cluster
loads a read-only kubeconfig mounted at config.KUBECONFIG_DIR/<cluster>. Every
method here is read-only (get/list). Objects are returned as raw JSON-shaped
dicts (camelCase keys, same as `kubectl get -o json`) so the pure logic in
app/capabilities/ can be unit-tested against kubectl fixtures with no live cluster.
"""
import os
import threading

from app import config

_clients = {}
_lock = threading.Lock()


class ClusterUnavailable(Exception):
    """Raised when a cluster has no read access configured / reachable."""


class ClusterClient:
    def __init__(self, cluster, api_client):
        from kubernetes import client as kclient

        self.cluster = cluster
        self._api = api_client
        self._core = kclient.CoreV1Api(api_client)
        self._apps = kclient.AppsV1Api(api_client)
        self._custom = kclient.CustomObjectsApi(api_client)

    def _d(self, obj):
        # kubernetes model -> dict with JSON (camelCase) keys, matching kubectl.
        return self._api.sanitize_for_serialization(obj)

    def list_pods(self, namespace=None):
        t = config.K8S_TIMEOUT_SEC
        r = (self._core.list_namespaced_pod(namespace, _request_timeout=t) if namespace
             else self._core.list_pod_for_all_namespaces(_request_timeout=t))
        return self._d(r)["items"]

    def list_nodes(self):
        return self._d(self._core.list_node(_request_timeout=config.K8S_TIMEOUT_SEC))["items"]

    def get_deployment(self, name, namespace):
        return self._d(self._apps.read_namespaced_deployment(
            name, namespace, _request_timeout=config.K8S_TIMEOUT_SEC))

    def list_deployments(self, namespace=None):
        t = config.K8S_TIMEOUT_SEC
        r = (self._apps.list_namespaced_deployment(namespace, _request_timeout=t) if namespace
             else self._apps.list_deployment_for_all_namespaces(_request_timeout=t))
        return self._d(r)["items"]

    def list_events(self, namespace, name=None):
        fs = f"involvedObject.name={name}" if name else None
        r = self._core.list_namespaced_event(
            namespace, field_selector=fs, _request_timeout=config.K8S_TIMEOUT_SEC)
        return self._d(r)["items"]

    def pod_metrics(self, namespace=None):
        """metrics.k8s.io pod usage; [] if metrics-server is absent."""
        try:
            t = config.K8S_TIMEOUT_SEC
            if namespace:
                r = self._custom.list_namespaced_custom_object(
                    "metrics.k8s.io", "v1beta1", namespace, "pods", _request_timeout=t)
            else:
                r = self._custom.list_cluster_custom_object(
                    "metrics.k8s.io", "v1beta1", "pods", _request_timeout=t)
            return r.get("items", [])
        except Exception:  # noqa: BLE001
            return []

    def node_metrics(self):
        try:
            r = self._custom.list_cluster_custom_object(
                "metrics.k8s.io", "v1beta1", "nodes", _request_timeout=config.K8S_TIMEOUT_SEC)
            return r.get("items", [])
        except Exception:  # noqa: BLE001
            return []


def _build_api_client(cluster):
    from kubernetes import client as kclient, config as kconfig

    if cluster == config.SELF_CLUSTER:
        kconfig.load_incluster_config()
        return kclient.ApiClient()
    path = os.path.join(config.KUBECONFIG_DIR, cluster)
    if not os.path.isfile(path):
        raise ClusterUnavailable(f"`{cluster}` is not reachable (no read access configured)")
    return kconfig.new_client_from_config(config_file=path)


def get_client(cluster):
    """Cached read-only client for `cluster`. Raises ClusterUnavailable if not wired."""
    with _lock:
        c = _clients.get(cluster)
        if c is None:
            c = ClusterClient(cluster, _build_api_client(cluster))
            _clients[cluster] = c
        return c
