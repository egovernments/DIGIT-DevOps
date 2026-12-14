"""Best-effort outbound alert when an ingest introduces new critical findings.

Enabled only when settings.ALERT_WEBHOOK_URL is set; otherwise every call here
is a no-op. The payload carries a Slack/Teams-compatible `text` summary plus
structured fields so a generic consumer can parse it. Failures never propagate
to the ingest -- this runs after the DB commit and swallows every error.
"""
import logging

import requests
from django.conf import settings

log = logging.getLogger(__name__)

# Cap the per-alert finding list so a first-ever scan of a noisy service does not
# post a wall of CVEs; the count is always exact.
MAX_LISTED = 25


def _dashboard_url(org, repo, service, branch):
    host = (getattr(settings, "PUBLIC_HOST", "") or "").strip("/")
    if not host:
        return ""
    prefix = (getattr(settings, "URL_PREFIX", "") or "").strip("/")
    base = f"https://{host}" + (f"/{prefix}" if prefix else "")
    return f"{base}/service/{org}/{repo}/{service}/?branch={branch}"


def notify_new_criticals(ctx, new_findings):
    """POST an alert for `new_findings` (list of finding dicts, all CRITICAL).

    `ctx` = {organization, repository, service, kind, branch, run_id}. No-op when
    the webhook is unconfigured or there are no new criticals."""
    url = getattr(settings, "ALERT_WEBHOOK_URL", "")
    if not url or not new_findings:
        return False
    n = len(new_findings)
    where = f"{ctx['organization']}/{ctx['repository']} · {ctx['service']}"
    text = (f":rotating_light: {n} new critical "
            f"{'finding' if n == 1 else 'findings'} in {where} "
            f"({ctx['kind']} scan, {ctx['branch']})")
    link = _dashboard_url(ctx["organization"], ctx["repository"],
                          ctx["service"], ctx["branch"])
    if link:
        text += f"\n{link}"
    payload = {
        "text": text,
        "event": "new_criticals",
        "count": n,
        "organization": ctx["organization"], "repository": ctx["repository"],
        "service": ctx["service"], "kind": ctx["kind"], "branch": ctx["branch"],
        "run_id": ctx.get("run_id", ""), "dashboard_url": link,
        "findings": [
            {"vuln_id": f.get("vuln_id", ""), "pkg": f.get("pkg", ""),
             "installed": f.get("installed", ""), "fixed": f.get("fixed", ""),
             "title": f.get("title", ""), "url": f.get("url", "")}
            for f in new_findings[:MAX_LISTED]
        ],
    }
    try:
        r = requests.post(url, json=payload,
                          timeout=int(getattr(settings, "ALERT_TIMEOUT", 8)))
        r.raise_for_status()
        return True
    except requests.RequestException as e:
        log.warning("new-critical alert POST failed for %s: %s", where, e)
        return False
