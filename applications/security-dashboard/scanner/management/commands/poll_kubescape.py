"""Collect Kubescape posture (configuration + image CVEs) for a cluster.

Local:     python manage.py poll_kubescape unified-dev --kubeconfig ~/.kube/unified-dev
In-cluster: python manage.py poll_kubescape unified-dev     (uses the SA token)

Locally this starts a short-lived `kubectl proxy` because the cluster uses
exec/cert auth a raw bearer token cannot replay; the proxy is torn down after.
"""
import os
import socket
import subprocess
import time

from django.core.management.base import BaseCommand

from scanner.sources.kubescape import reconcile_kubescape, NotOnboarded
from scanner.models import ClusterPosture


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class Command(BaseCommand):
    help = "Collect Kubescape configuration + image-CVE posture for a cluster."

    def add_arguments(self, parser):
        parser.add_argument("cluster", nargs="?",
                            default=os.environ.get("POLICY_CLUSTER", "unified-dev"))
        parser.add_argument("--kubeconfig", default=os.environ.get("POLICY_KUBECONFIG"))
        parser.add_argument("--context", default=None)
        parser.add_argument("--base", default=None,
                            help="API base URL (e.g. an existing kubectl proxy)")
        parser.add_argument("--server", default=None,
                            help="Remote cluster API server URL (used with --token-file/--ca-file)")
        parser.add_argument("--token-file", default=None,
                            help="File holding a bearer token for the remote --server")
        parser.add_argument("--ca-file", default=None,
                            help="CA cert file verifying the remote --server")
        parser.add_argument("--framework", default=os.environ.get("KS_FRAMEWORK", "cis-v1.12.0"))

    def handle(self, *args, **opts):
        cluster = opts["cluster"]
        log = lambda m: self.stdout.write(m)
        base, proxy, token, ca = opts["base"], None, None, None

        if opts["server"]:
            # Remote cluster: talk straight to its API with a mounted read-only token.
            base = opts["server"]
            token = open(opts["token_file"]).read().strip() if opts["token_file"] else None
            ca = opts["ca_file"] or None
        else:
            in_cluster = os.path.exists("/var/run/secrets/kubernetes.io/serviceaccount/token")
            if not base and not in_cluster:
                base, proxy = self._start_proxy(opts, log)

        try:
            reconcile_kubescape(cluster, base=base, token=token, ca=ca,
                                framework_id=opts["framework"], log=log)
            self.stdout.write(self.style.SUCCESS(f"kubescape: {cluster} collected"))
        except NotOnboarded as e:
            ClusterPosture.objects.update_or_create(
                cluster=cluster,
                defaults={"reachable": False, "reason": f"not-onboarded: {e}"})
            self.stdout.write(self.style.WARNING(f"kubescape: {cluster} not onboarded ({e})"))
        except Exception as e:
            ClusterPosture.objects.update_or_create(
                cluster=cluster, defaults={"reachable": False, "reason": str(e)[:500]})
            self.stderr.write(self.style.ERROR(f"kubescape: {cluster} unreachable: {e}"))
        finally:
            if proxy:
                proxy.terminate()
                try:
                    proxy.wait(timeout=10)
                except Exception:
                    proxy.kill()

    def _start_proxy(self, opts, log):
        port = _free_port()
        env = dict(os.environ)
        if opts["kubeconfig"]:
            env["KUBECONFIG"] = opts["kubeconfig"]
        cmd = ["kubectl", "proxy", f"--port={port}"]
        if opts["context"]:
            cmd += ["--context", opts["context"]]
        log(f"  starting kubectl proxy on 127.0.0.1:{port}")
        proxy = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, env=env)
        base = f"http://127.0.0.1:{port}"
        for _ in range(30):
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=1):
                    break
            except OSError:
                if proxy.poll() is not None:
                    err = (proxy.stderr.read() or b"").decode()[:300]
                    raise RuntimeError(f"kubectl proxy failed: {err}")
                time.sleep(0.3)
        return base, proxy
