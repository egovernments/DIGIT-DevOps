"""Normalize incoming scan reports into a flat list of finding dicts.

Accepts either:
  * native Trivy JSON  -> {"Results": [{"Target", "Vulnerabilities": [...]}]}
  * simplified format  -> {"findings": [{"id","pkg","installed","fixed","severity","title","url"}]}
"""


def _norm(sev):
    return (sev or "UNKNOWN").upper()


def parse_report(report):
    if not isinstance(report, dict):
        return []
    out = []

    # Native Trivy
    if "Results" in report:
        for res in report.get("Results") or []:
            target = res.get("Target", "")
            for v in (res.get("Vulnerabilities") or []):
                out.append({
                    "vuln_id": v.get("VulnerabilityID", ""),
                    "pkg": v.get("PkgName", ""),
                    "installed": v.get("InstalledVersion", ""),
                    "fixed": v.get("FixedVersion", ""),
                    "severity": _norm(v.get("Severity")),
                    "title": v.get("Title", "") or v.get("Description", "")[:240],
                    "url": v.get("PrimaryURL", ""),
                    "target": target,
                })
        return out

    # Simplified dashboard format
    for f in report.get("findings") or []:
        out.append({
            "vuln_id": f.get("id", "") or f.get("vuln_id", ""),
            "pkg": f.get("pkg", ""),
            "installed": f.get("installed", ""),
            "fixed": f.get("fixed", ""),
            "severity": _norm(f.get("severity")),
            "title": f.get("title", ""),
            "url": f.get("url", ""),
            "target": f.get("target", ""),
        })
    return out
