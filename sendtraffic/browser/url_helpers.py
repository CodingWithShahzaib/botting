"""Same-origin / internal link checks for browser navigation."""

from __future__ import annotations

import random
from urllib.parse import urljoin, urlparse

from sendtraffic.urls import target_origin


def resolve_link_href(page_url: str, href: str) -> str:
    """Resolve ``a[href]`` against the current page URL."""
    return urljoin(page_url, href.strip())


def _host_key(hostname: str | None) -> str:
    if not hostname:
        return ""
    h = hostname.lower()
    if h.startswith("www."):
        h = h[4:]
    return h


def is_internal_link(target_url: str, origin_url: str, internal_only: bool) -> bool:
    """
    If ``internal_only`` is False, all http(s) links are allowed.
    Relative URLs and same-host links are internal; cross-host is not.
    """
    if not internal_only:
        return True
    o = urlparse(origin_url)
    t = urlparse(target_url)
    if t.scheme in ("mailto", "tel", "javascript", "data", "blob"):
        return False
    if not t.netloc:
        return True
    return _host_key(t.hostname) == _host_key(o.hostname)


def pick_browser_referrer_url(target_url: str) -> str:
    """Search-style referrer URLs (mirrors HTTP generator spirit)."""
    base = target_origin(target_url)
    referers = [
        "https://www.google.com/",
        "https://www.bing.com/",
        "https://duckduckgo.com/",
        base,
    ]
    return random.choice(referers)
