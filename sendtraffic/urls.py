"""URL helpers."""

from __future__ import annotations

from urllib.parse import urlparse


def target_origin(url: str) -> str:
    p = urlparse(url)
    if not p.scheme or not p.netloc:
        return url.rstrip("/") + "/"
    return f"{p.scheme}://{p.netloc}/"
