from django.conf import settings
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from ..models import Organization, Repository
from .pull import apply_ingest


def _authorized(request):
    token = getattr(settings, "INGEST_TOKEN", "")
    if not token:
        return True
    hdr = request.headers.get("Authorization", "")
    return hdr == f"Bearer {token}" or hdr == f"Token {token}"


@api_view(["POST"])
def ingest(request):
    """Ingest one Trivy scan for one service on one branch.

    JSON body:
      organization, repository, service, kind ("code"|"image"),
      branch (default master), gate ("pass"|"fail", optional — else computed),
      run_id?, pipeline?, report (trivy json | {findings:[...]})
    Replaces the prior scan of the same (service, kind, branch).
    """
    if not _authorized(request):
        return Response({"detail": "invalid ingest token"},
                        status=status.HTTP_401_UNAUTHORIZED)

    res = apply_ingest(request.data or {}, alert=True)
    if res is None:
        return Response(
            {"detail": "organization, repository, service and kind(code|image) are required"},
            status=status.HTTP_400_BAD_REQUEST)
    return Response(res, status=status.HTTP_201_CREATED)


@api_view(["POST"])
def onboard(request):
    """Register a repo (and optional pipeline/status) without a scan payload."""
    if not _authorized(request):
        return Response({"detail": "invalid ingest token"},
                        status=status.HTTP_401_UNAUTHORIZED)
    d = request.data or {}
    org_name = (d.get("organization") or "").strip()
    repo_name = (d.get("repository") or "").strip()
    if not (org_name and repo_name):
        return Response({"detail": "organization and repository required"},
                        status=status.HTTP_400_BAD_REQUEST)
    org, _ = Organization.objects.get_or_create(name=org_name)
    repo, _ = Repository.objects.get_or_create(organization=org, name=repo_name)
    if d.get("pipeline"):
        repo.pipeline = d["pipeline"]
    if d.get("status") in dict(Repository.STATUS):
        repo.status = d["status"]
    repo.save()
    return Response({"organization": org_name, "repository": repo_name,
                     "status": repo.status}, status=status.HTTP_200_OK)
