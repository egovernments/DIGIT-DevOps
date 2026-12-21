import datetime
import re
from zoneinfo import ZoneInfo

from dateutil import parser as dateparser
from dateutil.relativedelta import relativedelta

from app import config

_IST = ZoneInfo(config.TZ)

INTENTS = {
    "change": {"change", "reschedule", "move", "shift", "retime"},
    "pause": {"pause", "hold", "disable"},
    "resume": {"resume", "unpause", "enable", "reenable", "re-enable"},
    "status": {"status"},
    "list": {"list", "clusters"},
    "help": {"help"},
}
# Priority: a time-change ("change ... to <time>") wins over a bare enable/resume
# when a command mentions both, so the specific new time is never dropped.
_INTENT_PRIORITY = ("change", "pause", "resume", "status", "list", "help")
_DOWN_WORDS = {"scale-down", "scaledown", "down", "stop"}
_UP_WORDS = {"scale-up", "scaleup", "up", "start"}
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_STRUCTURAL = set().union(*INTENTS.values()) | {"to", "at", "for", "the", "cluster", "on", "by"}

# Relative time: "in 30m", "in 2h", "after 1d6h", "in 30 minutes from now".
_REL_RE = re.compile(
    r"(?i)\b(?:in|after)\s+"
    r"((?:\d+\s*(?:days?|hours?|hrs?|minutes?|mins?|[dhm])\s*)+)"
    r"(?:\s+from\s+now)?"
)
# A time is present at all (absolute or relative): guards plain-English inference.
_TIMEISH = re.compile(
    r"(?i)\b(\d{1,2}[:.]\d{2}|\d{1,2}\s*[ap]\.?m|\d{1,2}[/-]\d{1,2}"
    r"|tomorrow|tonight|today|noon|midnight)\b"
)


def _rel_minutes(blob):
    total = 0
    for n, unit in re.findall(r"(\d+)\s*([a-z]+)", blob.lower()):
        u = unit[0]
        total += int(n) * (1440 if u == "d" else 60 if u == "h" else 1)
    return total


def _looks_timed(raw):
    low = raw.lower()
    return bool(_REL_RE.search(low) or _TIMEISH.search(low)
                or any(m in low for m in _MONTHS))


class ParseError(Exception):
    pass


class Parsed:
    def __init__(self, intent, cluster=None, kind=None, when=None, duration_min=None, reason=None):
        self.intent = intent
        self.cluster = cluster
        self.kind = kind
        self.when = when            # tz-aware UTC datetime
        self.duration_min = duration_min
        self.reason = reason


def _parse_duration(tok):
    m = re.fullmatch(r"(?:(\d+)d)?(?:(\d+)h)?(?:(\d+)m)?", tok)
    if not m or not any(m.groups()):
        return None
    days, hours, mins = (int(x) if x else 0 for x in m.groups())
    total = days * 1440 + hours * 60 + mins
    return total or None


def _find_intent(low):
    present = set(low)
    for intent in _INTENT_PRIORITY:
        if present & INTENTS[intent]:
            return intent
    return None


def _find_cluster(low, clusters):
    for tok in low:
        t = tok.strip(",")
        if t in clusters:
            return t
    return None


def _find_kind(low):
    joined = " ".join(low)
    if "scale down" in joined or any(t in _DOWN_WORDS for t in low):
        return "down"
    if "scale up" in joined or any(t in _UP_WORDS for t in low):
        return "up"
    return None


def _normalize_time(s):
    s = re.sub(r"(?i)(\d{1,2})(st|nd|rd|th)\b", r"\1", s)        # 19th -> 19
    s = re.sub(r"(\d{1,2})\.(\d{2})", r"\1:\2", s)               # 2.30 -> 2:30
    s = re.sub(r"(?i)(\d)\s*([ap])\.?\s*m\.?\b", r"\1 \2m", s)   # 6am / 2 a.m. -> 6 am
    return re.sub(r"\s+", " ", s).strip()


def _clean_reason(s):
    s = re.sub(r"\s+", " ", s).strip(" ,.&:-")
    # Drop a leading marker word ("for my test" -> "my test", "because X" -> "X").
    s = re.sub(r"(?i)^(for|because|cuz|coz|cause|reason|note|as)\b[:\s-]*", "", s).strip(" ,.&:-")
    return s or None


# Command scaffolding to drop when a reason is extracted (verbs, direction, cluster,
# time connectors, bare durations) so only the human justification survives.
_CHANGE_SKIP = (set().union(*INTENTS.values()) | _DOWN_WORDS | _UP_WORDS
                | {"scale", "to", "at", "in", "after", "from", "now"})


def _strip_struct(text, cluster):
    if not text:
        return None
    skip = _CHANGE_SKIP | {cluster}
    kept = [w for w in text.split()
            if w.lower().strip(",@") not in skip
            and not re.fullmatch(r"\d+[a-z]*", w.lower().strip(","))]
    return _clean_reason(" ".join(kept))


def _relative_change(raw, now, cluster):
    """A relative offset ("... in 30m") -> (when, reason) for a change; else (None, None)."""
    m = _REL_RE.search(raw)
    if not m:
        return None, None
    total = _rel_minutes(m.group(1))
    if total <= 0:
        return None, None
    rest = raw[:m.start()] + " " + raw[m.end():]
    return now + datetime.timedelta(minutes=total), _strip_struct(rest, cluster)


def _find_datetime(raw, now):
    # Split once on the first separator so a reason that itself contains
    # "to"/"at" stays with the tail instead of truncating the time.
    parts = re.split(r"(?i)\s+to\s+|\s+at\s+|\s*@\s*", raw, maxsplit=1)
    tail = parts[-1] if len(parts) > 1 else raw
    tail = _normalize_time(tail)
    had_year = bool(re.search(r"\b20\d{2}\b", tail))
    had_date = (
        (bool(re.search(r"\b\d{1,2}\b", tail)) and any(m in tail.lower() for m in _MONTHS))
        or bool(re.search(r"\b\d{1,2}[/-]\d{1,2}\b", tail))
    )
    # Zero the time fields so an unspecified minute/second fills with 0, not "now".
    default = now.replace(hour=0, minute=0, second=0, microsecond=0)
    try:
        # fuzzy_with_tokens returns the tokens NOT used for the date -> the reason.
        dt, leftover = dateparser.parse(tail, fuzzy_with_tokens=True, default=default)
    except (ValueError, OverflowError):
        return None, None
    if dt is None:
        return None, None
    reason = _clean_reason("".join(leftover))
    dt = dt.replace(tzinfo=_IST) if dt.tzinfo is None else dt.astimezone(_IST)
    if dt <= now:
        if had_date and not had_year:
            dt = dt + relativedelta(years=1)
        elif not had_date:
            dt = dt + datetime.timedelta(days=1)
    return dt, reason


def parse(text, clusters, now=None):
    now = now or datetime.datetime.now(_IST)
    raw = (text or "").strip()
    if not raw:
        return Parsed("help")
    tokens = raw.split()
    low = [t.lower() for t in tokens]

    intent = _find_intent(low)
    # Plain-English fallback: a bare direction plus a time ("scale down X in 30m",
    # "unified-dev scale-up tomorrow 6am") means move that next run.
    if intent is None and _find_kind(low) and _looks_timed(raw):
        intent = "change"
    if intent in (None, "help"):
        return Parsed("help")
    if intent in ("status", "list"):
        return Parsed(intent)

    cluster = _find_cluster(low, clusters)
    if not cluster:
        raise ParseError("Which cluster? Known: " + ", ".join(sorted(clusters)) + ".")

    if intent == "resume":
        kind = _find_kind(low) or "down"
        return Parsed("resume", cluster=cluster, kind=kind)

    if intent == "pause":
        dur, dur_tok = None, None
        for orig, lo in zip(tokens, low):
            d = _parse_duration(lo.strip(","))
            if d is not None:
                dur, dur_tok = d, orig
                break
        if dur is None:
            raise ParseError("How long? Give a duration like `2d`, `12h`, `2d6h`.")
        _skip = _STRUCTURAL | _DOWN_WORDS | _UP_WORDS | {cluster}
        reason = " ".join(
            orig for orig, lo in zip(tokens, low)
            if lo.strip(",") not in _skip and orig != dur_tok
        ).strip()
        return Parsed("pause", cluster=cluster, kind="down",
                      duration_min=dur, reason=_clean_reason(reason))

    # intent == change
    kind = _find_kind(low)
    if not kind:
        raise ParseError("Scale-down or scale-up? Say e.g. `scale-down` or `scale-up`.")
    when, reason = _relative_change(raw, now, cluster)
    if when is None:
        when, reason = _find_datetime(raw, now)
        reason = _strip_struct(reason, cluster)
    if when is None:
        raise ParseError("I couldn't read the new time. Try `19 Dec 2:30 AM` "
                         "(also ok: `2.30am`, `02:30`) or a relative `in 2h` / `in 30m`.")
    if when <= now:
        raise ParseError(f"That time is in the past: {when.strftime('%d %b %Y, %H:%M IST')}.")
    return Parsed("change", cluster=cluster, kind=kind,
                  when=when.astimezone(datetime.timezone.utc), reason=reason)
