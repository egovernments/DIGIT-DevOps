"""Code Build dispatcher — branch/tag build + recent runs.

Read paths (branches, tags, build-config, runs) use cached GitHub data via the
GitHub App token, so they load for everyone and never break with a user session.
The write path (workflow_dispatch) is gated by BUILD_DISPATCH_ENABLED and by the
signed-in user's GitHub repo access, checked server-side with the App token
(collaborators/{user}/permission) using only the durable session username.
"""
import time
from concurrent.futures import ThreadPoolExecutor

import requests
from django.conf import settings
from django.shortcuts import get_object_or_404, render
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from ..sources import github
from ..models import Organization, Repository


def _full(org, repo):
    return f"{org}/{repo}"


def _oauth_user(request):
    """GitHub login forwarded by oauth2-proxy (None until set_xauthrequest is on
    and the ingress forwards X-Auth-Request-User)."""
    return (request.headers.get("X-Auth-Request-User")
            or request.headers.get("X-Forwarded-User")
            or request.headers.get("X-Auth-Request-Preferred-Username"))


def _oauth_token(request):
    """The signed-in user's GitHub token forwarded by oauth2-proxy
    (pass_access_token + set_xauthrequest). None until those are on."""
    return (request.headers.get("X-Auth-Request-Access-Token")
            or request.headers.get("X-Forwarded-Access-Token"))


# Per-(user, repo) permission cache so a page load is at most one GitHub call.
_ACCESS_CACHE = {}

# Permission levels that may dispatch a workflow (GitHub requires write+).
BUILD_LEVELS = ("admin", "maintain", "write")


def _user_level(user, full):
    """The signed-in user's permission on the repo, read SERVER-SIDE with the
    GitHub App token (GET /collaborators/{user}/permission): admin|maintain|
    write|triage|read|None. Only needs the username (from the durable session),
    not the user's own GitHub token, so it never expires mid-session.
    Cached per (user, repo) for githubCacheTtl."""
    if not user:
        return None
    key = (user, full)
    now = time.time()
    hit = _ACCESS_CACHE.get(key)
    if hit and hit[0] > now:
        return hit[1]
    level = None
    try:
        r = requests.get(
            f"{settings.GITHUB_API}/repos/{full}/collaborators/{user}/permission",
            headers=github._headers(), timeout=8)
        if r.ok:
            j = r.json() or {}
            p = (j.get("user") or {}).get("permissions") or {}
            if p:
                level = ("admin" if p.get("admin") else "maintain" if p.get("maintain")
                         else "write" if p.get("push") else "triage" if p.get("triage")
                         else "read" if p.get("pull") else None)
            else:
                legacy = j.get("permission")  # admin|write|read|none
                level = legacy if legacy in ("admin", "write", "read") else None
    except requests.RequestException:
        level = None
    _ACCESS_CACHE[key] = (now + settings.GITHUB_CACHE_TTL, level)
    return level


_TEAM_CACHE = {}


def _in_team(user, org_team):
    """True when the signed-in user is an active member of org/team-slug, read
    SERVER-SIDE via the GitHub App token. Cached per (user, team)."""
    if not user or not org_team or "/" not in org_team:
        return False
    org, slug = org_team.split("/", 1)
    key = (user, org_team)
    now = time.time()
    hit = _TEAM_CACHE.get(key)
    if hit and hit[0] > now:
        return hit[1]
    member = False
    try:
        r = requests.get(
            f"{settings.GITHUB_API}/orgs/{org}/teams/{slug}/memberships/{user}",
            headers=github._headers(), timeout=8)
        member = bool(r.ok and (r.json() or {}).get("state") == "active")
    except (requests.RequestException, ValueError):
        member = False
    _TEAM_CACHE[key] = (now + settings.GITHUB_CACHE_TTL, member)
    return member


def can_suppress(request):
    """(can_suppress, user): True only for an explicit allowed login or a member
    of SUPPRESS_ALLOWED_TEAM. Gates risk-acceptance across the estate."""
    user = _oauth_user(request)
    if not user:
        return False, user
    if user in settings.SUPPRESS_ALLOWED_USERS:
        return True, user
    return _in_team(user, settings.SUPPRESS_ALLOWED_TEAM), user


def can_build(request, org, repo):
    """(can_build, user, level): True only when dispatch is globally enabled AND
    the signed-in user has write+ access to this repo (checked server-side via the
    GitHub App token). Drives the greyed-out Run-build UI; dispatch re-checks."""
    user = _oauth_user(request)
    if not settings.BUILD_DISPATCH_ENABLED or not user:
        return False, user, None
    level = _user_level(user, _full(org, repo))
    return (level in BUILD_LEVELS), user, level


def build_page(request, org, repo):
    """Render the shell instantly; branches/tags/config/runs load async (<2s page)."""
    repository = get_object_or_404(Repository, organization__name=org, name=repo)
    cb, user, level = can_build(request, org, repo)
    ctx = {
        "repository": repository, "org": org, "repo": repo,
        "default_branch": settings.DEFAULT_BRANCH,
        "registry_namespace": settings.REGISTRY_NAMESPACE,
        "dispatch_enabled": settings.BUILD_DISPATCH_ENABLED,
        "can_build": cb, "oauth_user": user, "access_level": level,
        "orgs": Organization.objects.order_by("name"),
        "active_org": org, "active_nav": "build",
    }
    return render(request, "scanner/build.html", ctx)


@api_view(["GET"])
def build_access_api(request):
    """Per-repo build access for the signed-in user across the whole estate —
    drives the greyed-out cards on the Build list. {"enabled": bool,
    "access": {"org/repo": bool}}. One cached GitHub call per repo, in parallel."""
    user = _oauth_user(request)
    fulls = [f"{r.organization.name}/{r.name}"
             for r in Repository.objects.select_related("organization").all()]
    if not settings.BUILD_DISPATCH_ENABLED or not user:
        return Response({"enabled": bool(settings.BUILD_DISPATCH_ENABLED),
                         "access": {f: False for f in fulls}})
    with ThreadPoolExecutor(max_workers=8) as ex:
        access = dict(ex.map(
            lambda f: (f, _user_level(user, f) in BUILD_LEVELS), fulls))
    return Response({"enabled": True, "access": access})


@api_view(["GET"])
def build_refs_api(request, org, repo):
    """Branches + tags + default (async-loaded by the branch combo). Read with the
    GitHub App token so the page loads for everyone, independent of user sessions."""
    return Response(github.refs(_full(org, repo)))


@api_view(["GET"])
def build_runs_api(request, org, repo):
    """Recent Actions runs (async-loaded), read with the GitHub App token.
    ?fresh=1 bypasses the cache (used right after a dispatch to show the new run)."""
    fresh = bool(request.GET.get("fresh"))
    return Response(github.recent_runs(_full(org, repo), fresh=fresh))


@api_view(["GET"])
def build_config_api(request, org, repo):
    """Modules -> services for a ref (feeds the cascading dropdowns)."""
    ref = request.GET.get("ref") or github.refs(_full(org, repo))["default"]
    return Response(github.build_config(_full(org, repo), ref))


@api_view(["POST"])
def build_dispatch(request, org, repo):
    """Trigger the Code Build workflow — GATED until oauth2-proxy + access check."""
    if not settings.BUILD_DISPATCH_ENABLED:
        return Response(
            {"detail": "Build dispatch is disabled until GitHub login (oauth2-proxy) "
                       "is enabled and your repository build access is verified."},
            status=status.HTTP_403_FORBIDDEN)

    user = _oauth_user(request)
    if not user:
        return Response({"detail": "Sign in with GitHub to run a build."},
                        status=status.HTTP_401_UNAUTHORIZED)

    full = _full(org, repo)
    d = request.data or {}
    ref = (d.get("ref") or "").strip()
    inputs = d.get("inputs") or {}
    if not ref:
        return Response({"detail": "ref (branch or tag) is required"},
                        status=status.HTTP_400_BAD_REQUEST)

    # Re-check build access server-side (the greyed UI is advisory only): the
    # signed-in user must have write+ on this repo, checked via the App token.
    level = _user_level(user, full)
    if level not in BUILD_LEVELS:
        return Response({"detail": f"{user} does not have build access to {full}."},
                        status=status.HTTP_403_FORBIDDEN)

    # Dispatch is attributed to whoever's token signs it, so ALWAYS use the
    # signed-in user's forwarded token (never the App token) -> the Actions run
    # shows the user, not the App, as the triggerer. The App token is read-only
    # here (reads + the access check above); it never dispatches.
    utok = _oauth_token(request)
    if not utok:
        return Response(
            {"detail": "Your GitHub session expired for build dispatch. Refresh the "
                       "page to re-authenticate, then run the build.", "reauth": True},
            status=status.HTTP_401_UNAUTHORIZED)
    # Map the dashboard's selection to the Code Build workflow's inputs
    # (build_branch / all_services / service). workflow_dispatch runs on the
    # repo's DEFAULT branch (where code-build.yaml reliably exists); build_branch
    # is the branch/tag whose code is actually built. Booleans go as strings.
    all_services = str(inputs.get("scope", "")).lower() == "all"
    gh_inputs = {"build_branch": ref, "all_services": "true" if all_services else "false"}
    if not all_services:
        gh_inputs["service"] = inputs.get("service") or ""
    dispatch_ref = github.refs(full).get("default") or settings.DEFAULT_BRANCH
    url = (f"{settings.GITHUB_API}/repos/{full}/actions/workflows/"
           f"{settings.BUILD_WORKFLOW_FILE}/dispatches")
    r = requests.post(url, headers=github._headers(utok),
                      json={"ref": dispatch_ref, "inputs": gh_inputs}, timeout=10)
    if r.status_code == 204:
        return Response({"detail": "Build dispatched", "ref": ref}, status=status.HTTP_202_ACCEPTED)
    if r.status_code in (401, 403):
        return Response(
            {"detail": "GitHub rejected the dispatch — your session likely expired. "
                       "Refresh the page to re-authenticate, then run the build.",
             "reauth": True, "status": r.status_code},
            status=status.HTTP_401_UNAUTHORIZED)
    return Response({"detail": "GitHub rejected the dispatch", "status": r.status_code,
                     "body": r.text[:300]}, status=status.HTTP_502_BAD_GATEWAY)
