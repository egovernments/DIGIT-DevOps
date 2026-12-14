"""Sync the tracked estate from a CURATED repo list in config into the DB.

The home page shows ONLY the repos you list — no org-wide discovery. The list
lives in the Helm configmap (values: config.estate.repos) as repo names,
"org/name", or GitHub URLs:

    config:
      estate:
        defaultOrg: egovernments      # org used for bare names
        repos:
          - health-campaign-services
          - DIGIT-Core
          - DIGIT-Studio
          - digitnxt/digit3           # or org/name
          - https://github.com/egovernments/core-services   # or a URL

Each repo appears as 'Not onboarded' until a scan is ingested (a live repo is
never downgraded). By default the sync PRUNES repos no longer in the list (it
keeps any repo that has scans), so the home reflects the list exactly. No GitHub
token is needed for a curated list.

Optional org-wide discovery still works via ESTATE_ORGS (needs GITHUB_TOKEN).

Usage:  python manage.py sync_estate [--no-prune]
"""
import re

from django.conf import settings
from django.core.management.base import BaseCommand

from scanner.sources import github
from scanner.models import Organization, Repository, Scan


def parse_repo(entry, default_org):
    """'name' | 'org/name' | GitHub URL  ->  (org, name).  None if unusable."""
    e = (entry or "").strip().rstrip("/")
    if not e:
        return None
    if e.endswith(".git"):
        e = e[:-4]
    m = re.search(r"github\.com[/:]([^/]+)/([^/]+)", e)
    if m:
        return m.group(1), m.group(2)
    if "/" in e:
        org, name = e.split("/", 1)
        return org.strip(), name.strip()
    return default_org, e


class Command(BaseCommand):
    help = "Sync the curated estate (config.estate.repos) into the DB"

    def add_arguments(self, parser):
        parser.add_argument(
            "--no-prune", action="store_true",
            help="keep repos that are no longer in the list (default is to prune them)")

    def handle(self, *args, **opts):
        exclude = set(settings.ESTATE_EXCLUDE)
        default_org = settings.ESTATE_DEFAULT_ORG
        wanted = set()  # (org, name)

        for entry in settings.ESTATE_REPOS:
            p = parse_repo(entry, default_org)
            if p and f"{p[0]}/{p[1]}" not in exclude and p[1] not in exclude:
                wanted.add(p)

        # Optional org-wide discovery (off unless ESTATE_ORGS is set).
        for org in settings.ESTATE_ORGS:
            repos = github.list_org_repos(
                org,
                include_archived=settings.ESTATE_INCLUDE_ARCHIVED,
                include_forks=settings.ESTATE_INCLUDE_FORKS)
            if not repos:
                self.stderr.write(f"  {org}: 0 repos discovered (check GITHUB_TOKEN / access)")
            for r in repos:
                if f"{org}/{r['name']}" in exclude or r["name"] in exclude:
                    continue
                wanted.add((org, r["name"]))

        new = 0
        for on, rn in wanted:
            org_obj, _ = Organization.objects.get_or_create(name=on)
            repo, created = Repository.objects.get_or_create(organization=org_obj, name=rn)
            if repo.status not in ("live", "in_progress"):
                repo.status = "not_onboarded"
                repo.save(update_fields=["status"])
            new += int(created)

        pruned = 0
        if not opts["no_prune"]:
            for repo in Repository.objects.exclude(status="live").select_related("organization"):
                key = (repo.organization.name, repo.name)
                if key not in wanted and not Scan.objects.filter(service__repository=repo).exists():
                    repo.delete()
                    pruned += 1
            for org_obj in Organization.objects.all():
                if not org_obj.repositories.exists():
                    org_obj.delete()

        msg = f"Estate synced: {len(wanted)} tracked ({new} new)"
        if not opts["no_prune"]:
            msg += f", pruned {pruned}"
        self.stdout.write(self.style.SUCCESS(msg))
