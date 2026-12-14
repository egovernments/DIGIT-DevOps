"""Seed real (but not-yet-onboarded) repos so the overview reflects the estate.

These are real GitHub repositories with no scan data yet; they appear as
'Not onboarded' until a scan is ingested — an honest view of what the
centralized dashboard covers vs. what still needs onboarding.

Usage:  python manage.py seed_placeholders
"""
from django.core.management.base import BaseCommand

from scanner.models import Organization, Repository

PLACEHOLDERS = [
    ("egovernments", "core-services", "not_onboarded", ""),
    ("egovernments", "business-services", "not_onboarded", ""),
    ("egovernments", "municipal-services", "not_onboarded", ""),
    ("egovernments", "DIGIT-Frontend", "not_onboarded", ""),
    ("egovernments", "works", "not_onboarded", ""),
    ("egovernments", "utilities", "not_onboarded", ""),
    ("egovernments", "mgramseva", "not_onboarded", ""),
    ("egovernments", "sanitation-ui", "not_onboarded", ""),
    ("egovernments", "pt-calculator", "not_onboarded", ""),
    ("egovernments", "finance-collections", "not_onboarded", ""),
    ("egovernments", "configs", "not_onboarded", ""),
]


class Command(BaseCommand):
    help = "Seed not-onboarded / in-progress repositories for the overview"

    def handle(self, *args, **opts):
        n = 0
        for org_name, repo_name, status, pipeline in PLACEHOLDERS:
            org, _ = Organization.objects.get_or_create(name=org_name)
            repo, created = Repository.objects.get_or_create(
                organization=org, name=repo_name)
            # do not downgrade a repo that already has live scans
            if repo.status != "live":
                repo.status = status
                repo.pipeline = pipeline
                repo.save()
            n += 1
        self.stdout.write(self.style.SUCCESS(f"Seeded {n} placeholder repos"))
