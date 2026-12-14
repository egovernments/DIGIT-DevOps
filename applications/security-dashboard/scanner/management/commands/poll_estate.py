"""Reconcile every registered repo from the private security-reports blob store.

Runs on a 30-minute schedule (cron / k8s CronJob) so builds that landed while
this dashboard was down are picked up without any push. Idempotent and bounded
to the last 6 months of builds per (service, branch); see scanner/pull.py.

  python manage.py poll_estate                 # DB repos + settings.ESTATE_REPOS
  python manage.py poll_estate egovernments/health-campaign-services ...
"""
from django.core.management.base import BaseCommand

from scanner.models import Repository
from scanner.ingestion import pull


class Command(BaseCommand):
    help = "Pull latest Trivy build history from the security-reports blob store (idempotent)."

    def add_arguments(self, parser):
        parser.add_argument("repos", nargs="*", help="owner/name repos to poll")
        parser.add_argument("--days", type=int, default=pull.RETENTION_DAYS,
                            help="days of build history retained per (service, branch)")

    def handle(self, *args, **opts):
        names = set()
        for item in opts["repos"]:
            if "/" in item:
                names.add(item.split("/", 1)[1])
            elif item:
                names.add(item)
        if not opts["repos"]:
            for _org, name in pull.resolve_estate():
                names.add(name)
            for repo in Repository.objects.all():
                names.add(repo.name)

        if not names:
            self.stdout.write(self.style.WARNING(
                "No repos to poll (none registered and ESTATE_REPOS empty)."))
            return

        try:
            n_svc, n_scan = pull.reconcile_from_blob(
                repos=names, days=opts["days"],
                log=lambda m: self.stdout.write(m))
        except Exception as exc:  # one bad poll must not crash the cron
            self.stderr.write(self.style.ERROR(f"  blob reconcile failed: {exc}"))
            return

        self.stdout.write(self.style.SUCCESS(
            f"Polled {len(names)} repos from blob: {n_svc} services, "
            f"{n_scan} scans reconciled."))
