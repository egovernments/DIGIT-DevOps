"""Reconcile Kyverno policy violations from a cluster's PolicyReports.

  python manage.py poll_policies                         # in-cluster or default kubeconfig
  python manage.py poll_policies --cluster unified-dev --kubeconfig ~/.kube/unified-dev
"""
import os

from django.core.management.base import BaseCommand

from scanner.sources import kyverno


class Command(BaseCommand):
    help = "Pull Kyverno PolicyReport violations into the dashboard (replaces snapshot)."

    def add_arguments(self, parser):
        parser.add_argument("--cluster", default=os.environ.get("POLICY_CLUSTER", "unified-dev"))
        parser.add_argument("--kubeconfig", default=os.environ.get("POLICY_KUBECONFIG"))
        parser.add_argument("--server", default=None,
                            help="Remote cluster API server URL (used with --token-file/--ca-file)")
        parser.add_argument("--token-file", default=None,
                            help="File holding a bearer token for the remote --server")
        parser.add_argument("--ca-file", default=None,
                            help="CA cert file verifying the remote --server")

    def handle(self, *args, **opts):
        kubeconfig = opts["kubeconfig"]
        if kubeconfig:
            kubeconfig = os.path.expanduser(kubeconfig)
        token = open(opts["token_file"]).read().strip() if opts.get("token_file") else None
        try:
            n = kyverno.reconcile_policies(
                cluster=opts["cluster"], kubeconfig=kubeconfig,
                server=opts["server"], token=token, ca=opts["ca_file"],
                log=lambda m: self.stdout.write(m))
        except Exception as exc:
            self.stderr.write(self.style.ERROR(f"policy poll failed: {exc}"))
            return
        self.stdout.write(self.style.SUCCESS(
            f"Reconciled {n} policy violations for {opts['cluster']}."))
