from django.conf import settings


def view_branch():
    """Branch whose posture the read-only views display (default branch)."""
    return settings.DEFAULT_BRANCH


def branch_context(request):
    return {"view_branch": settings.DEFAULT_BRANCH}
