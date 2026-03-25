"""Parse hide.mn (hidemy.name) proxy list HTML — table with IP, Port, Type, etc."""

from __future__ import annotations

import re
import threading
from collections.abc import Callable
from dataclasses import dataclass

import requests
from bs4 import BeautifulSoup

from sendtraffic.generator import TrafficGenerator
from sendtraffic.proxy_scrape_util import fetch_scrape_page

_IP = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}$")


@dataclass(frozen=True)
class HideMnProxyRow:
    ip: str
    port: str
    country_city: str
    speed_raw: str
    proxy_type: str
    anonymity: str
    latest_update: str

    def proxy_line(self) -> str:
        return format_proxy_line(self.ip, self.port, self.proxy_type)


def format_proxy_line(ip: str, port: str, type_col: str) -> str:
    """
    Emit a line compatible with ``normalize_proxy_for_requests``:
    SOCKS* → explicit scheme; HTTP/HTTPS → ``ip:port`` (HTTP assumed).
    """
    u = type_col.upper()
    if "SOCKS5" in u:
        return f"socks5://{ip}:{port}"
    if "SOCKS4" in u:
        return f"socks4://{ip}:{port}"
    return f"{ip}:{port}"


def parse_speed_ms(speed_raw: str) -> int | None:
    m = re.search(r"(\d+)\s*ms", speed_raw, re.I)
    return int(m.group(1)) if m else None


def parse_hide_mn_proxy_table(html: str) -> list[HideMnProxyRow]:
    """
    First ``<table>`` on the page: columns IP, Port, Country/City, Speed, Type,
    Anonymity, Latest update (see `hide.mn <https://hide.mn/en/proxy-list/>`_).
    """
    soup = BeautifulSoup(html, "html.parser")
    table = soup.find("table")
    if table is None:
        raise ValueError("Could not find <table> (hide.mn layout may have changed).")

    rows: list[HideMnProxyRow] = []
    for tr in table.find_all("tr"):
        cells = tr.find_all("td")
        if len(cells) < 7:
            continue
        texts = [c.get_text(strip=True) for c in cells[:7]]
        if not _IP.match(texts[0]):
            continue
        rows.append(
            HideMnProxyRow(
                ip=texts[0],
                port=texts[1],
                country_city=texts[2],
                speed_raw=texts[3],
                proxy_type=texts[4],
                anonymity=texts[5],
                latest_update=texts[6],
            )
        )
    if not rows:
        raise ValueError("Table found but no data rows (blocked HTML or layout change).")
    return rows


def normalize_hide_mn_list_base(url: str) -> str:
    u = url.strip().split("#")[0].strip()
    if not u.endswith("/"):
        u = u + "/"
    return u


def fetch_hide_mn_multi_page(
    list_base: str,
    gen: TrafficGenerator,
    session: requests.Session,
    *,
    max_pages: int,
    page_step: int,
    full_browser_headers: bool,
    progress: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> list[HideMnProxyRow]:
    def log(msg: str) -> None:
        if progress:
            progress(msg)
        else:
            print(msg, flush=True)

    base = normalize_hide_mn_list_base(list_base)
    merged: list[HideMnProxyRow] = []
    seen: set[tuple[str, str]] = set()

    for i in range(max(1, max_pages)):
        if cancel_event is not None and cancel_event.is_set():
            log("--- cancelled ---")
            break
        url = base if i == 0 else f"{base.rstrip('/')}/?start={i * page_step}"
        log(f"--- fetch page {i + 1}: {url!r} ---")
        try:
            html = fetch_scrape_page(
                url,
                gen,
                session=session,
                full_browser_headers=full_browser_headers,
            )
        except requests.HTTPError as e:
            log(f"--- HTTP error ({e}); stopping pagination ---")
            break
        except requests.RequestException as e:
            log(f"--- request failed ({e}); stopping ---")
            break

        if "Just a moment" in html and "challenge-platform" in html:
            log(
                "--- Cloudflare interstitial; stopping pagination "
                "(try max_pages=1 or fetch from browser) ---"
            )
            break

        try:
            part = parse_hide_mn_proxy_table(html)
        except ValueError as e:
            log(f"--- parse error: {e}; stopping ---")
            break

        new = 0
        for r in part:
            key = (r.ip, r.port)
            if key in seen:
                continue
            seen.add(key)
            merged.append(r)
            new += 1
        log(f"--- page {i + 1}: +{new} unique rows (total {len(merged)}) ---")
        if new == 0:
            break

    return merged


def filter_hide_rows(
    rows: list[HideMnProxyRow],
    *,
    http_only: bool,
    socks_only: bool,
    anonymity_substr: str | None,
    speed_max_ms: int | None,
    country_substr: str | None,
) -> list[HideMnProxyRow]:
    out = rows
    if http_only:
        out = [
            r
            for r in out
            if "HTTP" in r.proxy_type.upper() and "SOCKS" not in r.proxy_type.upper()
        ]
    if socks_only:
        out = [r for r in out if "SOCKS" in r.proxy_type.upper()]
    if anonymity_substr:
        needle = anonymity_substr.strip().lower()
        out = [r for r in out if needle in r.anonymity.lower()]
    if speed_max_ms is not None:
        filtered: list[HideMnProxyRow] = []
        for r in out:
            ms = parse_speed_ms(r.speed_raw)
            if ms is None or ms <= speed_max_ms:
                filtered.append(r)
        out = filtered
    if country_substr:
        needle = country_substr.strip().lower()
        out = [r for r in out if needle in r.country_city.lower()]
    return out
