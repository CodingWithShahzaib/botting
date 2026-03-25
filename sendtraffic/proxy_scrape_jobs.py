"""Proxy list scrape jobs (shared by CLI scripts and GUI)."""

from __future__ import annotations

import logging
import sys
import threading
from dataclasses import dataclass
from pathlib import Path

import requests

from sendtraffic.config import Config
from sendtraffic.free_proxy_list_net import filter_free_proxy_rows, parse_proxy_table
from sendtraffic.generator import TrafficGenerator
from sendtraffic.hide_mn_proxy_list import (
    fetch_hide_mn_multi_page,
    filter_hide_rows,
)
from sendtraffic.proxy import _effective_proxy_connect_timeout
from sendtraffic.proxy_scrape_util import (
    empty_proxy_path,
    fetch_scrape_page,
    merge_proxy_file_with_lines,
    partition_proxy_lines,
    validate_proxy_lines,
)

logger = logging.getLogger(__name__)


@dataclass
class FreeProxyListJobParams:
    url: str = "https://free-proxy-list.net/en/"
    output_path: str = "proxies.txt"
    https_only: bool = False
    elite_only: bool = False
    country: str = ""
    user_agents_path: str = "user_agents.json"
    outbound_proxy_file: str = ""
    requests_ssl_verify: bool = True
    full_browser_headers: bool = False
    validate_proxies: bool = False
    check_url: str = ""
    check_timeout: float = 0.0
    validate_workers: int = 1


@dataclass
class HideMnJobParams:
    url: str = "https://hide.mn/en/proxy-list/"
    output_path: str = "proxies.txt"
    max_pages: int = 1
    page_step: int = 64
    http_only: bool = True
    socks_only: bool = False
    anonymity: str = ""
    speed_max_ms: int = 0
    country: str = ""
    user_agents_path: str = "user_agents.json"
    outbound_proxy_file: str = ""
    requests_ssl_verify: bool = True
    full_browser_headers: bool = False
    validate_proxies: bool = False
    check_url: str = ""
    check_timeout: float = 0.0
    validate_workers: int = 1


@dataclass
class ValidateProxyFileJobParams:
    file_path: str = "proxies.txt"
    check_url: str = ""
    check_timeout: float = 0.0
    # 0 = use Config.proxy_check_connect_timeout_sec, or auto from read timeout if that is also 0.
    check_connect_timeout: float = 0.0
    validate_workers: int = 32
    requests_ssl_verify: bool = True


def run_validate_proxy_file_job(
    params: ValidateProxyFileJobParams,
    *,
    log: logging.Logger | None = None,
    cancel_event: threading.Event | None = None,
) -> tuple[str, list[str], list[str], int]:
    """
    Read a proxy list file, probe each non-comment line, log progress.
    Returns (resolved_path, valid_lines, invalid_lines, skipped_blank_or_comment_count).
    """
    lg = log or logger

    def prog(msg: str) -> None:
        lg.info("%s", msg)

    cfg = Config()
    check_url = params.check_url.strip() or cfg.proxy_check_url
    check_timeout = (
        params.check_timeout if params.check_timeout > 0 else cfg.proxy_check_timeout_sec
    )
    check_connect_raw = (
        params.check_connect_timeout
        if params.check_connect_timeout > 0
        else cfg.proxy_check_connect_timeout_sec
    )
    conn_effective = _effective_proxy_connect_timeout(
        check_timeout,
        check_connect_raw if check_connect_raw > 0 else None,
    )
    path = Path(params.file_path.strip() or "proxies.txt")
    if not path.is_file():
        raise FileNotFoundError(str(path))

    skipped = 0
    candidates: list[str] = []
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        s = raw_line.strip()
        if not s or s.startswith("#"):
            skipped += 1
            continue
        candidates.append(s)

    if not candidates:
        raise ValueError(
            "No proxy lines to validate (file is empty or only blanks/comments)."
        )

    prog(
        f"Validating {len(candidates)} via {check_url!r} "
        f"(connect {conn_effective:.1f}s, read {check_timeout}s, "
        f"workers {max(1, params.validate_workers)})"
    )
    valid, invalid = partition_proxy_lines(
        candidates,
        check_url=check_url,
        check_timeout=check_timeout,
        check_connect_timeout=check_connect_raw,
        verify=params.requests_ssl_verify,
        workers=max(1, params.validate_workers),
        progress=prog,
        cancel_event=cancel_event,
    )
    prog(
        f"Validate summary: {len(valid)} OK, {len(invalid)} failed/skip-parse, "
        f"{skipped} blank/comment lines ignored."
    )
    return str(path.resolve()), valid, invalid, skipped


def run_free_proxy_list_job(
    params: FreeProxyListJobParams,
    *,
    log: logging.Logger | None = None,
    cancel_event: threading.Event | None = None,
) -> None:
    lg = log or logger

    def prog(msg: str) -> None:
        lg.info("%s", msg)

    proxy_path = params.outbound_proxy_file.strip() or empty_proxy_path()
    cfg = Config(
        target_url=params.url.strip() or "https://free-proxy-list.net/en/",
        user_agents_path=params.user_agents_path.strip() or "user_agents.json",
        validate_proxies_on_load=False,
        proxy_list_path=proxy_path,
        requests_ssl_verify=params.requests_ssl_verify,
    )
    check_url = params.check_url.strip() or cfg.proxy_check_url
    check_timeout = (
        params.check_timeout if params.check_timeout > 0 else cfg.proxy_check_timeout_sec
    )
    check_connect_raw = cfg.proxy_check_connect_timeout_sec

    gen = TrafficGenerator(cfg)
    session = requests.Session()
    if params.outbound_proxy_file.strip():
        proxy_dict = gen._pick_proxy_dict()
        if proxy_dict:
            session.proxies.update(proxy_dict)
            prog("Using outbound proxy for scrape request")
        else:
            prog("Outbound proxy file missing or empty; fetching direct")

    if cancel_event is not None and cancel_event.is_set():
        prog("Cancelled before fetch")
        return

    prog(f"Fetching {params.url!r} …")
    html = fetch_scrape_page(
        params.url,
        gen,
        session=session,
        full_browser_headers=params.full_browser_headers,
    )
    rows = parse_proxy_table(html)
    filtered = filter_free_proxy_rows(
        rows,
        https_only=params.https_only,
        elite_only=params.elite_only,
        country=params.country or None,
    )
    prog(f"Parsed {len(rows)} rows, {len(filtered)} after filters")

    probe_lines = [r.as_host_port() for r in filtered]

    if params.validate_proxies:
        prog(
            f"Validating {len(probe_lines)} via {check_url!r} "
            f"(timeout {check_timeout}s, workers {params.validate_workers})"
        )
        lines = validate_proxy_lines(
            probe_lines,
            check_url=check_url,
            check_timeout=check_timeout,
            check_connect_timeout=check_connect_raw,
            verify=cfg.requests_ssl_verify,
            workers=max(1, params.validate_workers),
            progress=prog,
            cancel_event=cancel_event,
        )
        prog(f"Done: {len(lines)} working (of {len(probe_lines)} checked)")
    else:
        lines = probe_lines

    out = params.output_path.strip() or "proxies.txt"
    text = "\n".join(lines) + ("\n" if lines else "")
    if out == "-":
        sys.stdout.write(text)
        prog(f"Wrote {len(lines)} lines to stdout")
        return
    merged, kept, added = merge_proxy_file_with_lines(out, lines)
    out_text = "\n".join(merged) + ("\n" if merged else "")
    Path(out).write_text(out_text, encoding="utf-8")
    prog(
        f"Saved {len(merged)} lines to {out} "
        f"({kept} kept from file, {added} new this run)"
    )


def run_hide_mn_job(
    params: HideMnJobParams,
    *,
    log: logging.Logger | None = None,
    cancel_event: threading.Event | None = None,
) -> None:
    if params.http_only and params.socks_only:
        raise ValueError("Cannot use both HTTP-only and SOCKS-only")

    lg = log or logger

    def prog(msg: str) -> None:
        lg.info("%s", msg)

    proxy_path = params.outbound_proxy_file.strip() or empty_proxy_path()
    cfg = Config(
        target_url=params.url.strip() or "https://hide.mn/en/proxy-list/",
        user_agents_path=params.user_agents_path.strip() or "user_agents.json",
        validate_proxies_on_load=False,
        proxy_list_path=proxy_path,
        requests_ssl_verify=params.requests_ssl_verify,
    )
    check_url = params.check_url.strip() or cfg.proxy_check_url
    check_timeout = (
        params.check_timeout if params.check_timeout > 0 else cfg.proxy_check_timeout_sec
    )
    check_connect_raw = cfg.proxy_check_connect_timeout_sec

    gen = TrafficGenerator(cfg)
    session = requests.Session()
    if params.outbound_proxy_file.strip():
        proxy_dict = gen._pick_proxy_dict()
        if proxy_dict:
            session.proxies.update(proxy_dict)
            prog("Using outbound proxy for scrape request")
        else:
            prog("Outbound proxy file missing or empty; fetching direct")

    rows = fetch_hide_mn_multi_page(
        params.url.strip() or "https://hide.mn/en/proxy-list/",
        gen,
        session,
        max_pages=max(1, params.max_pages),
        page_step=max(1, params.page_step),
        full_browser_headers=params.full_browser_headers,
        progress=prog,
        cancel_event=cancel_event,
    )
    if not rows:
        raise RuntimeError("No rows scraped (empty list or all fetches failed)")

    filtered = filter_hide_rows(
        rows,
        http_only=params.http_only,
        socks_only=params.socks_only,
        anonymity_substr=params.anonymity or None,
        speed_max_ms=params.speed_max_ms if params.speed_max_ms > 0 else None,
        country_substr=params.country or None,
    )
    prog(f"Total {len(rows)} unique from page(s), {len(filtered)} after filters")

    probe_lines = [r.proxy_line() for r in filtered]

    if params.validate_proxies:
        prog(
            f"Validating {len(probe_lines)} via {check_url!r} "
            f"(timeout {check_timeout}s, workers {params.validate_workers})"
        )
        lines = validate_proxy_lines(
            probe_lines,
            check_url=check_url,
            check_timeout=check_timeout,
            check_connect_timeout=check_connect_raw,
            verify=cfg.requests_ssl_verify,
            workers=max(1, params.validate_workers),
            progress=prog,
            cancel_event=cancel_event,
        )
        prog(f"Done: {len(lines)} working (of {len(probe_lines)} checked)")
    else:
        lines = probe_lines

    out = params.output_path.strip() or "proxies.txt"
    text = "\n".join(lines) + ("\n" if lines else "")
    if out == "-":
        sys.stdout.write(text)
        prog(f"Wrote {len(lines)} lines to stdout")
        return
    merged, kept, added = merge_proxy_file_with_lines(out, lines)
    out_text = "\n".join(merged) + ("\n" if merged else "")
    Path(out).write_text(out_text, encoding="utf-8")
    prog(
        f"Saved {len(merged)} lines to {out} "
        f"({kept} kept from file, {added} new this run)"
    )
