"""Shared HTTP fetch + proxy validation for list scrapers (no site-specific parsing)."""

from __future__ import annotations

import random
import tempfile
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import urlparse

import requests

from sendtraffic.generator import TrafficGenerator
from sendtraffic.http_profiles import fingerprint_row_from_user_agent
from sendtraffic.proxy import (
    check_proxy_works,
    normalize_proxy_for_requests,
    proxy_line_is_http_or_https_scheme,
)
from sendtraffic.ssl_util import requests_verify


def empty_proxy_path() -> str:
    p = Path(tempfile.gettempdir()) / "sendtraffic_scraper_no_proxy_file"
    return str(p)


def merge_proxy_file_with_lines(
    output_path: str, new_lines: list[str]
) -> tuple[list[str], int, int]:
    """
    Load existing non-comment proxy lines from ``output_path`` (if the file exists),
    then append any ``new_lines`` not already present. Order: file order first, then
    new lines in scrape order. Returns ``(merged, kept_from_file, newly_added)``.
    """
    path = Path(output_path)
    merged: list[str] = []
    seen: set[str] = set()
    kept_from_file = 0
    if path.is_file():
        for raw in path.read_text(encoding="utf-8").splitlines():
            s = raw.strip()
            if not s or s.startswith("#"):
                continue
            if s not in seen:
                seen.add(s)
                merged.append(s)
                kept_from_file += 1

    newly_added = 0
    for s in new_lines:
        t = s.strip()
        if not t:
            continue
        if t not in seen:
            seen.add(t)
            merged.append(t)
            newly_added += 1

    return merged, kept_from_file, newly_added


def compatible_browser_headers(gen: TrafficGenerator) -> dict[str, str]:
    ua = (
        random.choice(gen.user_agents)
        if gen.user_agents
        else gen._ua.random
    )
    return {
        "User-Agent": ua,
        "Accept": (
            "text/html,application/xhtml+xml,application/xml;q=0.9,"
            "image/avif,image/webp,*/*;q=0.8"
        ),
        "Accept-Language": "en-US,en;q=0.9",
        "Accept-Encoding": "gzip, deflate",
        "Connection": "keep-alive",
        "Upgrade-Insecure-Requests": "1",
        "Cache-Control": "max-age=0",
    }


def fetch_scrape_page(
    url: str,
    gen: TrafficGenerator,
    session: requests.Session | None = None,
    *,
    full_browser_headers: bool = False,
) -> str:
    lo, hi = gen.config.pre_request_delay_sec
    time.sleep(random.uniform(lo, hi))
    if full_browser_headers:
        ua = gen._pick_user_agent()
        headers = gen._request_headers(
            user_agent=ua,
            fingerprint_row=fingerprint_row_from_user_agent(ua),
            sec_fetch_site="none",
        )
    else:
        headers = compatible_browser_headers(gen)
    verify = requests_verify(gen.config.requests_ssl_verify)
    sess = session or requests.Session()
    parsed = urlparse(url)
    host = parsed.hostname or ""
    if host:
        headers.setdefault("Host", host)
    r = sess.get(
        url,
        headers=headers,
        timeout=gen.config.request_timeout_sec,
        verify=verify,
    )
    r.raise_for_status()
    return r.text


def _default_progress(msg: str) -> None:
    print(msg, flush=True)


def validate_proxy_lines(
    lines: list[str],
    *,
    check_url: str,
    check_timeout: float,
    check_connect_timeout: float = 0.0,
    verify: bool | str,
    workers: int,
    progress: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> list[str]:
    """Probe each proxy line; emit progress per line. Returns lines that pass check."""
    n = len(lines)
    if n == 0:
        return []

    prog = progress if progress is not None else _default_progress
    verify_resolved = requests_verify(verify)
    conn_t = check_connect_timeout if check_connect_timeout > 0 else None

    def probe(line: str) -> tuple[str, bool, str]:
        if not proxy_line_is_http_or_https_scheme(line):
            return line, False, "fail"
        pd = normalize_proxy_for_requests(line.strip())
        if not pd:
            return line, False, "skip"
        ok = check_proxy_works(
            pd,
            check_url,
            check_timeout,
            verify=verify_resolved,
            connect_timeout=conn_t,
        )
        return line, ok, "ok" if ok else "fail"

    valid: list[str] = []
    if workers <= 1:
        for i, line in enumerate(lines, 1):
            if cancel_event is not None and cancel_event.is_set():
                prog("--- validation cancelled ---")
                break
            host_port, ok, tag = probe(line)
            status = "OK" if ok and tag != "skip" else ("SKIP" if tag == "skip" else "FAIL")
            prog(f"[{i}/{n}] {host_port} {status}")
            if ok:
                valid.append(host_port)
        return valid

    done = 0
    lock = threading.Lock()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        future_map = {pool.submit(probe, line): line for line in lines}
        for fut in as_completed(future_map):
            if cancel_event is not None and cancel_event.is_set():
                prog("--- validation cancelled ---")
                break
            host_port, ok, tag = fut.result()
            with lock:
                done += 1
                cur = done
            status = "OK" if ok and tag != "skip" else ("SKIP" if tag == "skip" else "FAIL")
            prog(f"[{cur}/{n}] {host_port} {status}")
            if ok:
                with lock:
                    valid.append(host_port)
    valid.sort()
    return valid


def partition_proxy_lines(
    lines: list[str],
    *,
    check_url: str,
    check_timeout: float,
    check_connect_timeout: float = 0.0,
    verify: bool | str,
    workers: int,
    progress: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> tuple[list[str], list[str]]:
    """
    Classify stripped proxy lines into working vs not (includes parse failures as not working).
    Preserves original order within each list. ``lines`` must be non-empty stripped strings.
    """
    n = len(lines)
    if n == 0:
        return [], []

    prog = progress if progress is not None else _default_progress
    verify_resolved = requests_verify(verify)
    conn_t = check_connect_timeout if check_connect_timeout > 0 else None

    def probe_one(line: str) -> tuple[str, bool, str]:
        if not proxy_line_is_http_or_https_scheme(line):
            return line, False, "fail"
        pd = normalize_proxy_for_requests(line)
        if not pd:
            return line, False, "skip"
        ok = check_proxy_works(
            pd,
            check_url,
            check_timeout,
            verify=verify_resolved,
            connect_timeout=conn_t,
        )
        return line, ok, "ok" if ok else "fail"

    valid: list[str] = []
    invalid: list[str] = []

    if workers <= 1:
        for i, line in enumerate(lines, 1):
            if cancel_event is not None and cancel_event.is_set():
                prog("--- validation cancelled ---")
                break
            ln, ok, tag = probe_one(line)
            status = "OK" if ok else ("SKIP" if tag == "skip" else "FAIL")
            prog(f"[{i}/{n}] {ln} {status}")
            if ok:
                valid.append(ln)
            else:
                invalid.append(ln)
        return valid, invalid

    def probe_idx(idx: int, line: str) -> tuple[int, str, bool, str]:
        if not proxy_line_is_http_or_https_scheme(line):
            return idx, line, False, "fail"
        pd = normalize_proxy_for_requests(line)
        if not pd:
            return idx, line, False, "skip"
        ok = check_proxy_works(
            pd,
            check_url,
            check_timeout,
            verify=verify_resolved,
            connect_timeout=conn_t,
        )
        return idx, line, ok, "ok" if ok else "fail"

    results: list[tuple[int, str, bool, str]] = []
    done = 0
    lock = threading.Lock()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        future_map = {
            pool.submit(probe_idx, i, line): i for i, line in enumerate(lines)
        }
        for fut in as_completed(future_map):
            if cancel_event is not None and cancel_event.is_set():
                prog("--- validation cancelled ---")
                break
            idx, host, ok, tag = fut.result()
            with lock:
                done += 1
                cur = done
            status = "OK" if ok else ("SKIP" if tag == "skip" else "FAIL")
            prog(f"[{cur}/{n}] {host} {status}")
            results.append((idx, host, ok, tag))

    results.sort(key=lambda t: t[0])
    for _idx, host, ok, _tag in results:
        if ok:
            valid.append(host)
        else:
            invalid.append(host)
    return valid, invalid
