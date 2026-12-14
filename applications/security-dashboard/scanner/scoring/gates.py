"""Gate verdict logic — mirrors the reusable-build engine (code gate + image gate).

A service's verdict is derived from its code and image scan gates for a branch:
  code fail & image fail -> Failed
  image fail only        -> Image Blocked
  code fail only         -> Code Blocked
  both pass              -> Passed
"""
from django.conf import settings

# key, label, css-class slug  (css class reused in templates)
VERDICTS = {
    "failed": "Failed",
    "image_blocked": "Image Blocked",
    "code_blocked": "Code Blocked",
    "passed": "Passed",
    "none": "No scan",
}


def service_verdict(code_pass, image_pass):
    """Each arg: True (pass) | False (blocked) | None (no scan of that kind)."""
    code_blocked = code_pass is False
    image_blocked = image_pass is False
    if code_blocked and image_blocked:
        key = "failed"
    elif image_blocked:
        key = "image_blocked"
    elif code_blocked:
        key = "code_blocked"
    elif code_pass is None and image_pass is None:
        key = "none"
    else:
        key = "passed"
    return {"key": key, "label": VERDICTS[key]}


def compute_gate_passed(findings):
    """Fallback gate when CI sends no explicit result: blocked if any finding
    has a severity in GATE_BLOCK_SEVERITIES (default CRITICAL)."""
    block = set(getattr(settings, "GATE_BLOCK_SEVERITIES", ["CRITICAL"]))
    for f in findings:
        sev = (f.get("severity") or "").upper()
        if sev in block:
            return False
    return True
