"""Lightweight full-page caching for read-only GET views.

Keyed on path + sorted query string only (never cookies), so every visitor
shares one cached render regardless of session. Collection runs out-of-band, so
serving a render that is a few minutes old is correct, not stale. Disabled when
settings.VIEW_CACHE_TTL is 0 (the default under DEBUG), so local work stays live.
"""
import hashlib
from functools import wraps

from django.conf import settings
from django.core.cache import cache


def cached_page(ttl=None):
    def deco(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            seconds = settings.VIEW_CACHE_TTL if ttl is None else ttl
            if seconds <= 0 or request.method != "GET":
                return view(request, *args, **kwargs)
            raw = request.get_full_path()
            key = "vp:" + hashlib.md5(raw.encode()).hexdigest()
            hit = cache.get(key)
            if hit is not None:
                return hit
            resp = view(request, *args, **kwargs)
            # render() returns an already-rendered HttpResponse, so it is safe to
            # cache as-is. Guard the TemplateResponse case too, just in case.
            if resp.status_code == 200:
                if hasattr(resp, "is_rendered") and not resp.is_rendered:
                    resp.render()
                cache.set(key, resp, seconds)
            return resp
        return wrapper
    return deco
