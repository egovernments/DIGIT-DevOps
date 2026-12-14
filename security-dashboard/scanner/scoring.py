"""Security score — the engine's 0-10 score, shown as 'percent secured'.

This reproduces exactly what the reusable-build engine publishes as each
service's top-level `score` and what its gh-pages dashboard gauges show:
  score10 = round(code_w * code_score + image_w * image_score)   # 0-10, weights 0.4/0.6
  percent = score10 * 10                                         # 0,10,...,100
The 0-10 value is rounded FIRST (as the engine does), then scaled, so the
dashboard never drifts from the authoritative per-service score. Colour bands
mirror the gh-pages gauge: score <=3 red, 4-6 amber, >=7 green.
"""
from django.conf import settings


def weights():
    return (
        float(getattr(settings, "CODE_WEIGHT", 0.4)),
        float(getattr(settings, "IMAGE_WEIGHT", 0.6)),
    )


def score10(code_score, image_score):
    """Engine's 0-10 weighted score (None when neither scan ran)."""
    code_w, image_w = weights()
    pairs = []
    if code_score is not None:
        pairs.append((code_score, code_w))
    if image_score is not None:
        pairs.append((image_score, image_w))
    if not pairs:
        return None
    wsum = sum(w for _, w in pairs)
    return round(sum(s * w for s, w in pairs) / wsum)


def security_percent(code_score, image_score):
    s = score10(code_score, image_score)
    return None if s is None else s * 10


def band(percent):
    """CSS slug for colour-coding a percent (None -> 'none').

    Mirrors the gh-pages gauge: >=70 green, 40-60 amber, <=30 red.
    """
    if percent is None:
        return "none"
    if percent >= 90:
        return "excellent"
    if percent >= 70:
        return "good"
    if percent >= 40:
        return "fair"
    return "poor"


def score_obj(code_score, image_score):
    p = security_percent(code_score, image_score)
    return {"pct": p, "band": band(p)}
