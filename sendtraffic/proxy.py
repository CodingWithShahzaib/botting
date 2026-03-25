"""Proxy parsing, validation, and file loading."""

from __future__ import annotations

import os

import requests

from sendtraffic.config import Config
from sendtraffic.ssl_util import requests_verify


def _effective_proxy_connect_timeout(
    read_timeout: float, connect_timeout: float | None
) -> float:
    """Cap time spent on TCP + proxy tunnel; dead hosts fail faster than ``read_timeout``."""
    if connect_timeout is not None and connect_timeout > 0:
        return connect_timeout
    rt = max(read_timeout, 0.1)
    return min(6.0, max(1.0, rt * 0.35))


def proxy_line_is_http_or_https_scheme(line: str) -> bool:
    """
    True for ``host:port`` (loaded as HTTP) and ``http://`` / ``https://`` URLs.
    False for ``socks4://``, ``socks5://``, ``socks5h://``, etc.
    """
    s = line.strip()
    if not s:
        return False
    low = s.lower()
    if "://" not in low:
        return True
    return low.startswith(("http://", "https://"))


def normalize_proxy_for_requests(proxy_line: str) -> dict[str, str] | None:
    """
    Build a requests-compatible proxies dict. One URL per line, e.g.:
      http://user:pass@host:8080
      socks5h://user:pass@host:1080
      socks5://host:1080
    """
    line = proxy_line.strip()
    if not line:
        return None
    if "://" not in line:
        line = f"http://{line}"
    if line.startswith("socks5://"):
        line = "socks5h://" + line[len("socks5://") :]
    return {"http": line, "https": line}


def check_proxy_works(
    proxies: dict[str, str],
    check_url: str,
    timeout: float,
    verify: bool | str = True,
    *,
    connect_timeout: float | None = None,
) -> bool:
    """
    ``timeout`` is the read-phase ceiling; connect uses ``connect_timeout`` or a
    shorter auto value so unreachable proxies release workers quickly.
    Uses ``stream=True`` and closes the body without downloading it.
    """
    v = requests_verify(verify)
    read_t = max(timeout, 0.1)
    conn_t = _effective_proxy_connect_timeout(read_t, connect_timeout)
    try:
        with requests.get(
            check_url,
            proxies=proxies,
            timeout=(conn_t, read_t),
            verify=v,
            stream=True,
        ) as r:
            return r.status_code < 500
    except requests.RequestException:
        return False


def load_proxy_list_from_file(config: Config) -> list[dict[str, str]]:
    path = config.proxy_list_path
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        lines = [ln.strip() for ln in f if ln.strip()]
    if not lines:
        return []

    if config.validate_proxies_on_load:
        from sendtraffic.proxy_scrape_util import partition_proxy_lines

        verify = requests_verify(config.requests_ssl_verify)
        w = max(1, min(config.proxy_load_validation_workers, len(lines)))
        valid, _invalid = partition_proxy_lines(
            lines,
            check_url=config.proxy_check_url,
            check_timeout=config.proxy_check_timeout_sec,
            check_connect_timeout=config.proxy_check_connect_timeout_sec,
            verify=verify,
            workers=w,
            progress=lambda *_args, **_kw: None,
        )
        lines = valid

    out: list[dict[str, str]] = []
    for line in lines:
        pd = normalize_proxy_for_requests(line)
        if pd:
            out.append(pd)
    return out


def requests_proxy_url_to_chrome(url: str) -> str:
    """Chrome --proxy-server expects ``socks5://``; requests often use ``socks5h://``."""
    if url.startswith("socks5h://"):
        return "socks5://" + url[len("socks5h://") :]
    return url


def load_browser_proxy_urls(config: Config) -> list[str]:
    """Proxy URLs suitable for Chrome, from the same file/validation as HTTP mode."""
    return [
        requests_proxy_url_to_chrome(pd["http"])
        for pd in load_proxy_list_from_file(config)
        if pd.get("http")
    ]
