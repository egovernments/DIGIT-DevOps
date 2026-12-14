"""Security-history helpers — turn ScanSnapshot rows into a secured% trend."""
from .scoring import band, security_percent


def service_series(service, branch, limit=15):
    """Recent secured% points for a service on a branch (oldest -> newest)."""
    snaps = list(service.snapshots.filter(branch=branch).order_by("created_at"))[-limit:]
    pts = []
    for s in snaps:
        p = security_percent(s.code_score, s.image_score)
        pts.append({"pct": p if p is not None else 0, "total": s.total,
                    "at": s.created_at, "build": s.build_id})
    return pts


def sparkline(pts, w=168, h=40, pad=4):
    """SVG geometry for a secured% sparkline (0-100). Returns None if too few points."""
    if len(pts) < 2:
        return None
    n = len(pts)
    xs = [pad + i * (w - 2 * pad) / (n - 1) for i in range(n)]
    ys = [h - pad - (pt["pct"] / 100) * (h - 2 * pad) for pt in pts]
    poly = " ".join(f"{x:.1f},{y:.1f}" for x, y in zip(xs, ys))
    last = pts[-1]
    return {
        "w": w, "h": h, "poly": poly,
        "area": f"{xs[0]:.1f},{h - pad:.1f} " + poly + f" {xs[-1]:.1f},{h - pad:.1f}",
        "x": f"{xs[-1]:.1f}", "y": f"{ys[-1]:.1f}",
        "pct": last["pct"], "band": band(last["pct"]),
    }


def trend_delta(pts):
    """Change in secured% and findings vs the previous build (None if <2 points)."""
    if len(pts) < 2:
        return None
    prev, cur = pts[-2], pts[-1]
    return {
        "pct": cur["pct"] - prev["pct"],
        "findings": cur["total"] - prev["total"],
    }
