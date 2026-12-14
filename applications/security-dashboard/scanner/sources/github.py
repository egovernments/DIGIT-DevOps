"""Live GitHub data for the Code Build dispatcher, cached for speed (<2s).

Reads branches, tags, build-config (modules/services) and recent workflow runs.
Uses a GitHub App installation token (auto-rotating, server-side) so access is
stable and never tied to a user's (8h) OAuth session; falls back to GITHUB_TOKEN.
All calls are cached (GITHUB_CACHE_TTL) and fail soft (return empty on error)
so a page never blocks on GitHub.
"""
import base64
import concurrent.futures as cf
import time
import urllib.parse as urlparse

import requests
import yaml
from django.conf import settings
from django.core.cache import cache

_session = requests.Session()


def _app_private_key():
    """App private-key PEM from inline env (with \\n unescaped) or a mounted file."""
    pem = settings.GITHUB_APP_PRIVATE_KEY
    if pem:
        return pem.replace("\\n", "\n")
    path = settings.GITHUB_APP_PRIVATE_KEY_PATH
    if path:
        try:
            with open(path) as f:
                return f.read()
        except OSError:
            return ""
    return ""


def installation_token():
    """A GitHub App installation token (cached ~40min; GitHub mints them 60min).

    Gives stable server-side GitHub access that never expires mid-session, so the
    dashboard no longer depends on the signed-in user's (8h) OAuth token. Returns
    '' when the App isn't configured, so callers fall back to GITHUB_TOKEN."""
    cid, inst = settings.GITHUB_APP_CLIENT_ID, settings.GITHUB_APP_INSTALLATION_ID
    pem = _app_private_key()
    if not (cid and inst and pem):
        return ""
    hit = cache.get("gh:app:insttoken")
    if hit:
        return hit
    try:
        import jwt as pyjwt
        now = int(time.time())
        assertion = pyjwt.encode({"iat": now - 60, "exp": now + 540, "iss": cid},
                                 pem, algorithm="RS256")
        r = _session.post(
            f"{settings.GITHUB_API}/app/installations/{inst}/access_tokens",
            headers={"Authorization": f"Bearer {assertion}",
                     "Accept": "application/vnd.github+json",
                     "X-GitHub-Api-Version": "2022-11-28"}, timeout=10)
        r.raise_for_status()
        tok = r.json()["token"]
        cache.set("gh:app:insttoken", tok, 2400)
        return tok
    except Exception:
        return ""


def _headers(token=None):
    h = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    tok = token or installation_token() or settings.GITHUB_TOKEN
    if tok:
        h["Authorization"] = f"Bearer {tok}"
    return h


def _raw(path, params=None, token=None):
    r = _session.get(f"{settings.GITHUB_API}{path}", headers=_headers(token),
                     params=params, timeout=8)
    r.raise_for_status()
    return r


def _get(path, params=None, token=None):
    return _raw(path, params, token).json()


def _last_page(resp):
    link = resp.links.get("last", {}).get("url", "")
    if not link:
        return 1
    q = urlparse.parse_qs(urlparse.urlparse(link).query)
    return int(q.get("page", [1])[0])


def _cached(key, fn):
    v = cache.get(key)
    if v is None:
        v = fn()
        cache.set(key, v, settings.GITHUB_CACHE_TTL)
    return v


def _tk(token):
    """Cache discriminator: authed reads (any user's token) share a bucket;
    tokenless reads get their own, so a no-token hit can't poison authed data."""
    return "auth" if token else "anon"


def _all_pages(path, token):
    """Fetch every page of a paginated list endpoint, pages 2..N in parallel."""
    first = _raw(path, {"per_page": 100, "page": 1}, token)
    items = first.json()
    last = _last_page(first)
    if last > 1:
        with cf.ThreadPoolExecutor(max_workers=8) as ex:
            for data in ex.map(
                    lambda p: _get(path, {"per_page": 100, "page": p}, token),
                    range(2, last + 1)):
                items += data
    return items


def refs(repo, token=None):
    """{'default': str, 'branches': [...], 'tags': [...]} — cached, fail-soft, parallel."""
    def fn():
        try:
            default = "master"
            with cf.ThreadPoolExecutor(max_workers=3) as ex:
                f_meta = ex.submit(_get, f"/repos/{repo}", None, token)
                f_branches = ex.submit(_all_pages, f"/repos/{repo}/branches", token)
                f_tags = ex.submit(_all_pages, f"/repos/{repo}/tags", token)
                default = (f_meta.result() or {}).get("default_branch", "master")
                branches = [b["name"] for b in f_branches.result()]
                tags = [t["name"] for t in f_tags.result()]
            pinned = [b for b in (default, "develop") if b in branches]
            rest = sorted(b for b in branches if b not in pinned)
            return {"default": default, "branches": pinned + rest, "tags": tags}
        except Exception:
            return {"default": "master", "branches": [], "tags": []}
    return _cached(f"gh:refs:{repo}:{_tk(token)}", fn)


def list_org_repos(org, token=None, include_archived=False, include_forks=False):
    """All repos in an org (or user), cached + fail-soft. Filters archived/forks."""
    def fn():
        try:
            try:
                items = _all_pages(f"/orgs/{org}/repos", token)
            except Exception:
                items = _all_pages(f"/users/{org}/repos", token)
            out = []
            for r in items:
                if not include_archived and r.get("archived"):
                    continue
                if not include_forks and r.get("fork"):
                    continue
                out.append({"name": r["name"], "pushed_at": r.get("pushed_at", "")})
            return out
        except Exception:
            return []
    return _cached(f"gh:orgrepos:{org}:{int(include_archived)}:{int(include_forks)}", fn)


def build_config(repo, ref, token=None):
    """Parse build/build-config.yml at a ref -> {module: [services]}. Fail-soft."""
    def fn():
        try:
            data = _get(f"/repos/{repo}/contents/{settings.BUILD_CONFIG_PATH}",
                        {"ref": ref}, token=token)
            raw = base64.b64decode(data["content"]).decode()
            doc = yaml.safe_load(raw) or {}
            return _extract_modules(doc)
        except Exception:
            return {}
    return _cached(f"gh:config:{repo}:{ref}:{_tk(token)}", fn)


def _extract_modules(doc):
    """Group an eGov build-config.yml by module -> [services] with build detail.

    A config entry name is a path `builds/<repo>/<module>/<job>` (job folders like
    `product-17` build a differently-named image like `product`). We group by the
    folder above the job (`<module>`) and, per job, surface the app image + its
    optional `-db` sibling so the UI can show what gets built.
    """
    out = {}
    cfg = doc.get("config") if isinstance(doc, dict) else None
    items = cfg if isinstance(cfg, list) else (doc if isinstance(doc, list) else [])
    for entry in items:
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("name") or entry.get("module") or "").strip()
        parts = [p for p in name.split("/") if p]
        job = parts[-1] if parts else (name or "service")
        module = parts[-2] if len(parts) >= 2 else "services"
        app = db = None
        for b in entry.get("build", []) or []:
            if not isinstance(b, dict):
                continue
            img = str(b.get("image-name") or b.get("name") or "").strip()
            rec = {"image": img or job,
                   "work_dir": str(b.get("work-dir") or "").strip(),
                   "dockerfile": str(b.get("dockerfile") or "").strip()}
            if img.endswith("-db"):
                db = db or rec
            elif app is None:
                app = rec
        if app is None:
            continue
        out.setdefault(module, []).append({
            "job": job,
            "image": app["image"],
            "work_dir": app["work_dir"],
            "dockerfile": app["dockerfile"],
            "db_image": db["image"] if db else "",
            "db_work_dir": db["work_dir"] if db else "",
        })
    return out


def recent_runs(repo, token=None, limit=12, fresh=False):
    """Recent Code Build runs. Returns {"runs": [...], "error": str|None} so the
    caller can tell a GitHub access error apart from an empty repo. Fail-soft.

    Filtered to BUILD_RUN_FILTER (default 'Build') so gh-pages/deploy runs don't
    crowd out build runs; falls back to all runs if nothing matches.
    """
    def _name(r):
        return (r.get("name") or r.get("display_title", "") or "")

    def _is_build(r):
        n = _name(r).lower()
        path = (r.get("path") or "").lower()
        # Exclude GitHub's own Pages/deploy system workflows that also say "build".
        if "pages build and deployment" in n or n.startswith("pages "):
            return False
        # The real Code Build runs are named "Build — Code · <svc>" or live in the
        # code-build workflow; match those, not every workflow that says "build(er)".
        if "build — code" in n or "build - code" in n:
            return True
        wf = (settings.BUILD_WORKFLOW_FILE or "").lower()
        return "code-build" in path or (wf and path.endswith("/" + wf))

    def _empty_leg(r):
        # Skipped matrix legs render as "Build — Code ·  ()" — drop the clutter.
        n = _name(r)
        return (r.get("conclusion") == "skipped"
                or "·  (" in n or n.strip().endswith("· ()"))

    def _dur(r):
        a = r.get("run_started_at") or r.get("created_at")
        b = r.get("updated_at")
        try:
            from datetime import datetime
            fa = datetime.fromisoformat(a.replace("Z", "+00:00"))
            fb = datetime.fromisoformat(b.replace("Z", "+00:00"))
            s = int((fb - fa).total_seconds())
            return s if s >= 0 else 0
        except Exception:
            return 0

    def fn():
        # Distinguish a GitHub read error from a genuinely empty repo so the UI can
        # say "access denied" instead of a misleading "no runs yet".
        try:
            data = _get(f"/repos/{repo}/actions/runs",
                        {"per_page": 100}, token=token)
        except requests.HTTPError as e:
            code = getattr(getattr(e, "response", None), "status_code", 0)
            return {"runs": [], "error": f"GitHub returned {code} reading Actions runs — "
                    "the dashboard's GitHub App likely lacks Actions:Read on this repo."}
        except Exception:
            return {"runs": [], "error": "GitHub Actions is not reachable right now."}
        allruns = data.get("workflow_runs", [])
        picked = [r for r in allruns if _is_build(r) and not _empty_leg(r)]
        # Fall back to non-Pages runs rather than Pages noise.
        source = (picked or [r for r in allruns
                             if "pages build and deployment" not in _name(r).lower()])[:limit]
        runs = []
        for r in source:
            runs.append({
                "name": _name(r),
                "status": r.get("conclusion") or r.get("status", ""),
                "branch": r.get("head_branch", ""),
                "sha": (r.get("head_sha") or "")[:7],
                "created_at": r.get("created_at", ""),
                "duration": _dur(r),
                "event": r.get("event", ""),
                "run_number": r.get("run_number"),
                "url": r.get("html_url", ""),
            })
        return {"runs": runs, "error": None}
    key = f"gh:runs:{repo}:{_tk(token)}"
    if fresh:
        cache.delete(key)  # force a live fetch (e.g. right after a dispatch)
    return _cached(key, fn)
