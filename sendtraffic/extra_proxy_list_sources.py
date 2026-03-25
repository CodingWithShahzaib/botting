"""Plain-text and JSON public proxy list parsers + merge helpers (HTTP/HTTPS only)."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import requests

from sendtraffic.config import Config
from sendtraffic.generator import TrafficGenerator
from sendtraffic.proxy import proxy_line_is_http_or_https_scheme
from sendtraffic.proxy_scrape_util import (
    empty_proxy_path,
    fetch_scrape_page,
    merge_proxy_file_with_lines,
)

logger = logging.getLogger(__name__)

# shiftytr/proxy-list
SHIFTYTR_PROXY_TXT = (
    "https://raw.githubusercontent.com/shiftytr/proxy-list/master/proxy.txt"
)

# TheSpeedX/SOCKS-List (HTTP list only; socks4/socks5 lists are not fetched)
SPEEDX_HTTP = "https://raw.githubusercontent.com/TheSpeedX/SOCKS-List/master/http.txt"

# ProxyScrape v2 (free)
PROXYSCRAPE_BASE = "https://api.proxyscrape.com/v2/"

# Geonode
GEONODE_API = "https://proxylist.geonode.com/api/proxy-list"

# proxyscan.io (may redirect or fail; still attempted)
DEFAULT_PROXYSCAN_URL = (
    "https://www.proxyscan.io/api/proxy?format=json&limit=20"
    "&type=http,https"
)

_HOST_PORT_LINE = re.compile(
    r"^\s*([^:\s]+|\[[0-9a-fA-F:.]+\]):(\d{1,5})\s*$"
)


def lines_host_port_scheme(body: str, scheme: str) -> list[str]:
    """Each non-empty line is host:port → ``{scheme}://host:port`` (HTTP/HTTPS only)."""
    scheme = scheme.strip().lower()
    if scheme not in ("http", "https"):
        raise ValueError(f"unsupported scheme {scheme!r} (only http, https)")
    out: list[str] = []
    for raw in body.splitlines():
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        if "://" in s:
            low = s.lower()
            if low.startswith(("http://", "https://")):
                out.append(s)
            continue
        m = _HOST_PORT_LINE.match(s)
        if not m:
            continue
        host, port = m.group(1), m.group(2)
        out.append(f"{scheme}://{host}:{port}")
    return out


def lines_from_geonode_json(body: str) -> list[str]:
    data = json.loads(body)
    rows = data.get("data")
    if not isinstance(rows, list):
        return []
    out: list[str] = []
    for item in rows:
        if not isinstance(item, dict):
            continue
        ip = item.get("ip")
        port = item.get("port")
        if not ip or port is None:
            continue
        port_s = str(port).strip()
        protos = item.get("protocols")
        if not isinstance(protos, list) or not protos:
            protos = ["http"]
        for p in protos:
            pl = str(p).lower().strip()
            if pl in ("socks5", "socks4"):
                continue
            if pl == "https":
                out.append(f"https://{ip}:{port_s}")
            elif pl == "http":
                out.append(f"http://{ip}:{port_s}")
            else:
                out.append(f"http://{ip}:{port_s}")
    return out


def _proxyscan_row_ip_port(row: dict) -> tuple[str, str] | None:
    ip = row.get("Ip") or row.get("IP") or row.get("ip")
    port = row.get("Port") if "Port" in row else row.get("port")
    if ip is None or port is None:
        return None
    return str(ip).strip(), str(port).strip()


def _scheme_for_proxyscan_type(type_raw: str) -> str:
    t = type_raw.lower().replace(" ", "")
    if "socks5" in t:
        return "socks5"
    if "socks4" in t:
        return "socks4"
    if "https" in t:
        return "https"
    return "http"


def lines_from_proxyscan_json(body: str) -> list[str]:
    data = json.loads(body)
    if isinstance(data, list):
        rows = data
    elif isinstance(data, dict):
        rows = data.get("proxies") or data.get("data") or data.get("result") or []
        if not isinstance(rows, list):
            return []
    else:
        return []
    out: list[str] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        ip_port = _proxyscan_row_ip_port(row)
        if not ip_port:
            continue
        ip, port = ip_port
        typ = str(
            row.get("Type")
            or row.get("type")
            or row.get("Proxy_Type")
            or row.get("protocol")
            or "http"
        )
        sch = _scheme_for_proxyscan_type(typ)
        if sch in ("socks4", "socks5"):
            continue
        out.append(f"{sch}://{ip}:{port}")
    return out


def merge_lines_into_file(
    output_path: str,
    lines: list[str],
    *,
    log: logging.Logger,
    label: str,
) -> None:
    out = output_path.strip() or "proxies.txt"
    http_lines = [ln for ln in lines if proxy_line_is_http_or_https_scheme(ln)]
    dropped = len(lines) - len(http_lines)
    if dropped:
        log.info("%s: dropped %d non-HTTP(S) line(s) before merge", label, dropped)
    merged, kept, added = merge_proxy_file_with_lines(out, http_lines)
    Path(out).write_text("\n".join(merged) + ("\n" if merged else ""), encoding="utf-8")
    log.info(
        "%s: merged %d lines into %s (%d kept from file, +%d new)",
        label,
        len(merged),
        out,
        kept,
        added,
    )


def fetch_merge_url(
    url: str,
    output_path: str,
    gen: TrafficGenerator,
    session: requests.Session,
    *,
    parse_body: Callable[[str], list[str]],
    log: logging.Logger,
    label: str,
    full_browser_headers: bool = False,
) -> None:
    log.info("%s: fetching %s …", label, url)
    body = fetch_scrape_page(
        url,
        gen,
        session=session,
        full_browser_headers=full_browser_headers,
    )
    lines = parse_body(body)
    log.info("%s: parsed %d proxy line(s)", label, len(lines))
    merge_lines_into_file(output_path, lines, log=log, label=label)


@dataclass
class ScrapeSessionParams:
    user_agents_path: str
    outbound_proxy_file: str
    requests_ssl_verify: bool


def build_generator_session(p: ScrapeSessionParams) -> tuple[TrafficGenerator, requests.Session]:
    proxy_path = p.outbound_proxy_file.strip() or empty_proxy_path()
    cfg = Config(
        target_url="https://example.com/",
        user_agents_path=p.user_agents_path.strip() or "user_agents.json",
        validate_proxies_on_load=False,
        proxy_list_path=proxy_path,
        requests_ssl_verify=p.requests_ssl_verify,
    )
    gen = TrafficGenerator(cfg)
    session = requests.Session()
    if p.outbound_proxy_file.strip():
        proxy_dict = gen._pick_proxy_dict()
        if proxy_dict:
            session.proxies.update(proxy_dict)
        else:
            logger.info("Outbound proxy file missing or empty; extra fetches go direct")
    return gen, session


def run_extra_public_proxy_fetches(
    output_path: str,
    session_params: ScrapeSessionParams,
    *,
    log: logging.Logger,
    full_browser_headers: bool = False,
    geonode_max_pages: int = 10,
    geonode_limit: int = 500,
    proxyscan_url: str = DEFAULT_PROXYSCAN_URL,
    skip_proxyscan: bool = False,
    skip_shiftytr: bool = False,
    skip_speedx: bool = False,
    skip_proxyscrape: bool = False,
    skip_geonode: bool = False,
) -> None:
    """
    Fetch several public lists (raw GitHub, ProxyScrape, Geonode, optional ProxyScan)
    and merge into ``output_path`` (dedupe, preserve existing order).
    """
    gen, session = build_generator_session(session_params)
    out = output_path.strip() or "proxies.txt"

    if not skip_shiftytr:
        try:
            fetch_merge_url(
                SHIFTYTR_PROXY_TXT,
                out,
                gen,
                session,
                parse_body=lambda b: lines_host_port_scheme(b, "http"),
                log=log,
                label="shiftytr/proxy-list",
                full_browser_headers=full_browser_headers,
            )
        except (OSError, ValueError, requests.RequestException) as e:
            log.warning("shiftytr/proxy-list: %s", e)

    if not skip_speedx:
        try:
            fetch_merge_url(
                SPEEDX_HTTP,
                out,
                gen,
                session,
                parse_body=lambda b: lines_host_port_scheme(b, "http"),
                log=log,
                label="TheSpeedX/http.txt",
                full_browser_headers=full_browser_headers,
            )
        except (OSError, ValueError, requests.RequestException) as e:
            log.warning("TheSpeedX/http.txt: %s", e)

    if not skip_proxyscrape:
        for protocol in ("http", "https"):
            q = (
                f"{PROXYSCRAPE_BASE}?request=getproxies&protocol={protocol}"
                "&timeout=10000&country=all"
            )
            try:
                fetch_merge_url(
                    q,
                    out,
                    gen,
                    session,
                    parse_body=lambda b, p=protocol: lines_host_port_scheme(b, p),
                    log=log,
                    label=f"proxyscrape/{protocol}",
                    full_browser_headers=full_browser_headers,
                )
            except (OSError, ValueError, requests.RequestException) as e:
                log.warning("proxyscrape %s: %s", protocol, e)

    if not skip_geonode and geonode_max_pages > 0:
        lim = max(1, min(geonode_limit, 500))
        for page in range(1, geonode_max_pages + 1):
            q = f"{GEONODE_API}?limit={lim}&page={page}"
            try:
                log.info("geonode: fetching page %s …", page)
                body = fetch_scrape_page(
                    q,
                    gen,
                    session=session,
                    full_browser_headers=full_browser_headers,
                )
                chunk = lines_from_geonode_json(body)
            except (OSError, ValueError, requests.RequestException, json.JSONDecodeError) as e:
                log.warning("geonode page %s: %s", page, e)
                break
            log.info("geonode page %s: parsed %d proxy line(s)", page, len(chunk))
            if not chunk:
                log.info("geonode: empty page %s, stopping pagination", page)
                break
            merge_lines_into_file(out, chunk, log=log, label=f"geonode page {page}")

    if not skip_proxyscan and proxyscan_url.strip():
        try:
            fetch_merge_url(
                proxyscan_url.strip(),
                out,
                gen,
                session,
                parse_body=lines_from_proxyscan_json,
                log=log,
                label="proxyscan.io",
                full_browser_headers=full_browser_headers,
            )
        except (OSError, ValueError, requests.RequestException, json.JSONDecodeError) as e:
            log.warning("proxyscan.io: %s (API may be unavailable or URL changed)", e)
