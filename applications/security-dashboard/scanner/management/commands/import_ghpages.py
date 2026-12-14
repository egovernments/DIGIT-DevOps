"""Import Trivy results published on a repo's gh-pages dashboard into the DB.

Reads /security/trivy/<service>/summary.json -> build_id -> data/builds/<id>.json
(custom format with code/image.findings), via the authenticated `gh` CLI.

Usage:  python manage.py import_ghpages egovernments/health-campaign-services
"""
import base64
import json
import subprocess

from django.core.management.base import BaseCommand
from django.utils import timezone

from scanner.models import Finding, Organization, Repository, Scan, Service


def gh_json(repo, path):
    out = subprocess.check_output(
        ["gh", "api", f"repos/{repo}/contents/{path}?ref=gh-pages", "--jq", ".content"])
    return json.loads(base64.b64decode(out))


class Command(BaseCommand):
    help = "Import a repo's gh-pages Trivy dashboard data"

    def add_arguments(self, parser):
        parser.add_argument("repo", help="owner/name, e.g. egovernments/health-campaign-services")
        parser.add_argument("--pipeline", default="reusable-build engine")
        parser.add_argument("--as-branch", default="",
                            help="override the branch label (e.g. force 'master' for a preview mirror)")

    def handle(self, *args, **opts):
        repo_full = opts["repo"]
        org_name, repo_name = repo_full.split("/", 1)
        branch_override = opts["as_branch"]
        now = timezone.now()

        org, _ = Organization.objects.get_or_create(name=org_name)
        repo, _ = Repository.objects.get_or_create(organization=org, name=repo_name)
        repo.status = "live"
        repo.pipeline = opts["pipeline"]
        repo.last_scan = now
        repo.save()

        svc_dirs = subprocess.check_output(
            ["gh", "api", f"repos/{repo_full}/contents/security/trivy?ref=gh-pages",
             "--jq", '.[] | select(.type=="dir") | .name']).decode().split()

        total_findings = 0
        for svc_name in svc_dirs:
            try:
                summ = gh_json(repo_full, f"security/trivy/{svc_name}/summary.json")
                build = gh_json(repo_full, f"security/trivy/{svc_name}/data/builds/{summ['build_id']}.json")
            except Exception as e:
                self.stderr.write(f"  skip {svc_name}: {e}")
                continue
            branch = branch_override or summ.get("branch") or (build.get("meta") or {}).get("branch", "master")
            svc, _ = Service.objects.get_or_create(repository=repo, name=svc_name)
            svc.last_scan = now
            svc.save()
            for kind in ("code", "image"):
                section = build.get(kind) or {}
                items = section.get("findings") or []
                sect = summ.get(kind) or {}
                gate = (sect.get("gate") or "").lower()
                gate_passed = True if gate == "pass" else (False if gate == "fail" else None)
                scan, _ = Scan.objects.get_or_create(service=svc, kind=kind, branch=branch)
                scan.gate_passed = gate_passed
                scan.score = sect.get("score")
                scan.save()
                scan.findings.all().delete()
                objs = [Finding(
                    scan=scan,
                    vuln_id=f.get("id", ""), pkg=f.get("pkg", ""),
                    installed=f.get("installed", ""), fixed=f.get("fixed", ""),
                    severity=(f.get("severity") or "UNKNOWN").upper(),
                    title=f.get("title", ""), url=f.get("url", ""),
                    target=section.get("artifact", svc_name),
                ) for f in items]
                Finding.objects.bulk_create(objs)
                total_findings += len(objs)
            self.stdout.write(f"  {svc_name}: code+image imported")

        self.stdout.write(self.style.SUCCESS(
            f"Imported {repo_full}: {len(svc_dirs)} services, {total_findings} findings"))
