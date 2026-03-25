"""Proxy probing: exit IP, latency, and geolocation (host + exit). Used by GUI overview."""

from __future__ import annotations

import json
import socket
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any
from urllib.parse import quote, urlparse

import requests

from sendtraffic.proxy import normalize_proxy_for_requests
from sendtraffic.ssl_util import requests_verify


def _parse_ip_from_json_response(r: requests.Response) -> str | None:
    try:
        data = r.json()
    except json.JSONDecodeError:
        return None
    if isinstance(data, dict) and "ip" in data:
        v = data.get("ip")
        if isinstance(v, str) and v.strip():
            return v.strip()
    if isinstance(data, dict) and "origin" in data:
        o = data.get("origin")
        if isinstance(o, str):
            return o.split(",")[0].strip()
    return None


def fetch_exit_ip_via_proxy(
    proxies: dict[str, str],
    *,
    timeout: float,
    verify: bool | str = True,
) -> tuple[str | None, float | None, str | None]:
    """
    HTTPS request through the proxy; returns (exit_ip, latency_seconds, error_message).
    Tries ipify first, then httpbin.
    """
    v = requests_verify(verify)
    candidates = (
        ("https://api.ipify.org?format=json", _parse_ip_from_json_response),
        ("https://httpbin.org/ip", _parse_ip_from_json_response),
    )
    last_err: str | None = None
    for url, parse_fn in candidates:
        t0 = time.perf_counter()
        try:
            r = requests.get(url, proxies=proxies, timeout=timeout, verify=v)
            dt = time.perf_counter() - t0
            if r.status_code >= 400:
                last_err = f"{url}: HTTP {r.status_code}"
                continue
            ip = parse_fn(r)
            if ip:
                return ip, dt, None
            last_err = f"{url}: could not parse IP from body"
        except requests.RequestException as e:
            last_err = f"{url}: {e}"
            continue
    return None, None, last_err or "unknown error"


def geo_lookup_ip(ip: str, *, timeout: float = 12.0) -> dict[str, Any] | None:
    """
    Free ip-api.com lookup (HTTP, no API key). Returns their JSON or None on failure.
    """
    try:
        enc = quote(ip, safe="")
        r = requests.get(
            f"http://ip-api.com/json/{enc}",
            params={
                "fields": "status,message,country,countryCode,regionName,city,zip,lat,lon,timezone,isp,org,as,asname,mobile,proxy,hosting,query"
            },
            timeout=timeout,
        )
        r.raise_for_status()
        data = r.json()
    except (requests.RequestException, json.JSONDecodeError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("status") != "success":
        return None
    return data


def resolve_hostname_ips(hostname: str) -> tuple[list[str], str | None]:
    """Resolve to IPv4/IPv6 addresses; returns (ips, error)."""
    try:
        infos = socket.getaddrinfo(hostname, None, type=socket.SOCK_STREAM)
    except OSError as e:
        return [], str(e)
    seen: set[str] = set()
    out: list[str] = []
    for item in infos:
        addr = item[4][0]
        if addr not in seen:
            seen.add(addr)
            out.append(addr)
    return out, None


def proxy_hostname_from_line(proxy_line: str) -> str | None:
    pd = normalize_proxy_for_requests(proxy_line)
    if not pd:
        return None
    u = urlparse(pd["http"])
    return u.hostname


def format_geo_lines(geo: dict[str, Any] | None, indent: str = "  ") -> list[str]:
    if not geo:
        return [f"{indent}(no geolocation data)"]
    lines = [
        f"{indent}Country: {geo.get('country', '?')} ({geo.get('countryCode', '?')})",
        f"{indent}Region: {geo.get('regionName', '?')}",
        f"{indent}City: {geo.get('city', '?')}  ZIP: {geo.get('zip', '?')}",
        f"{indent}Lat / Lon: {geo.get('lat', '?')}, {geo.get('lon', '?')}",
        f"{indent}Timezone: {geo.get('timezone', '?')}",
        f"{indent}ISP: {geo.get('isp', '?')}",
        f"{indent}Org: {geo.get('org', '?')}",
        f"{indent}AS: {geo.get('as', '?')}",
    ]
    if geo.get("asname"):
        lines.append(f"{indent}AS name: {geo.get('asname')}")
    flags = []
    if geo.get("mobile"):
        flags.append("mobile")
    if geo.get("proxy"):
        flags.append("flagged as proxy/VPN")
    if geo.get("hosting"):
        flags.append("hosting/datacenter")
    if flags:
        lines.append(f"{indent}Flags: {', '.join(flags)}")
    return lines


_GEO_TABLE_LABELS: tuple[tuple[str, str], ...] = (
    ("country", "Country"),
    ("countryCode", "Country code"),
    ("regionName", "Region"),
    ("city", "City"),
    ("zip", "ZIP"),
    ("lat", "Latitude"),
    ("lon", "Longitude"),
    ("timezone", "Timezone"),
    ("isp", "ISP"),
    ("org", "Organization"),
    ("as", "AS"),
    ("asname", "AS name"),
)


def _append_geo_table_rows(scope: str, geo: dict[str, Any] | None, rows: list[tuple[str, str | None]]) -> None:
    if not geo:
        return
    for key, label in _GEO_TABLE_LABELS:
        v = geo.get(key)
        if v is None or v == "":
            continue
        rows.append((f"{scope} · {label}", str(v)))
    flags: list[str] = []
    if geo.get("mobile"):
        flags.append("mobile")
    if geo.get("proxy"):
        flags.append("proxy/VPN")
    if geo.get("hosting"):
        flags.append("hosting/datacenter")
    if flags:
        rows.append((f"{scope} · Flags", ", ".join(flags)))


def inspect_report_table_rows(
    data: dict[str, Any], *, proxy_line: str
) -> list[tuple[str, str | None]]:
    """
    Rows for a 2-column table (Field, Value). Value None means a section header (span both columns).
    """
    rows: list[tuple[str, str | None]] = []
    rows.append(("Proxy line", proxy_line))
    if data.get("error"):
        rows.append(("Error", str(data["error"])))

    rows.append(("— Exit (through proxy) —", None))
    ex = data.get("exit") or {}
    if ex.get("ip"):
        rows.append(("Exit IP", str(ex["ip"])))
    if ex.get("latency_ms") is not None:
        rows.append(("Latency (ms)", str(ex["latency_ms"])))
    if not ex.get("ip") and ex.get("request_error"):
        rows.append(("Exit check", str(ex["request_error"])))
    _append_geo_table_rows("Exit", ex.get("geo"), rows)
    if ex.get("geo_error"):
        rows.append(("Exit geolocation", str(ex["geo_error"])))

    rows.append(("— Proxy host (from line) —", None))
    host = data.get("host") or {}
    hn = host.get("hostname")
    if hn:
        rows.append(("Hostname", str(hn)))
    else:
        rows.append(("Hostname", "—"))
    ips = host.get("ips") or []
    if ips:
        rows.append(("Resolved IPs", ", ".join(ips)))
    if host.get("resolve_error"):
        rows.append(("DNS", str(host["resolve_error"])))
    _append_geo_table_rows("Host", host.get("geo"), rows)
    if host.get("geo_error"):
        rows.append(("Host geolocation", str(host["geo_error"])))

    ex_ip = ex.get("ip")
    if ex_ip and ips and ex_ip in ips:
        rows.append(("Note", "Exit IP matches a resolved proxy host address."))
    elif ex_ip and ips:
        rows.append(
            (
                "Note",
                "Exit IP differs from resolved host — common for residential pools or multi-hop.",
            )
        )

    return rows


def inspect_proxy_line(
    proxy_line: str,
    *,
    timeout: float,
    verify_ssl: bool | str = True,
    lookup_host_geo: bool = True,
    lookup_exit_geo: bool = True,
) -> dict[str, Any]:
    """
    Build a report dict suitable for GUI or JSON.
    Keys: ok, error, exit, host
    """
    line = proxy_line.strip()
    out: dict[str, Any] = {
        "ok": False,
        "error": None,
        "exit": {
            "ip": None,
            "latency_ms": None,
            "request_error": None,
            "geo": None,
            "geo_error": None,
        },
        "host": {
            "hostname": None,
            "ips": [],
            "resolve_error": None,
            "geo": None,
            "geo_error": None,
        },
    }
    pd = normalize_proxy_for_requests(line)
    if not pd:
        out["error"] = "Could not parse proxy line (empty or invalid)."
        return out

    host = proxy_hostname_from_line(line)
    out["host"]["hostname"] = host
    if host and lookup_host_geo:
        ips, err = resolve_hostname_ips(host)
        out["host"]["ips"] = ips
        out["host"]["resolve_error"] = err
        target_ip = next((x for x in ips if ":" not in x), ips[0] if ips else None)
        if target_ip:
            g = geo_lookup_ip(target_ip, timeout=min(12.0, max(3.0, timeout)))
            if g:
                out["host"]["geo"] = g
            else:
                out["host"]["geo_error"] = "Geolocation lookup failed for proxy host IP."
        elif err:
            pass
        else:
            out["host"]["geo_error"] = "No addresses resolved for hostname."

    ip, lat_s, req_err = fetch_exit_ip_via_proxy(
        pd, timeout=timeout, verify=verify_ssl
    )
    ex = out["exit"]
    ex["ip"] = ip
    ex["request_error"] = req_err
    if lat_s is not None:
        ex["latency_ms"] = round(lat_s * 1000.0, 1)
    if ip and lookup_exit_geo:
        g = geo_lookup_ip(ip, timeout=min(12.0, max(3.0, timeout)))
        if g:
            ex["geo"] = g
        else:
            ex["geo_error"] = "Geolocation lookup failed for exit IP."

    out["ok"] = ip is not None
    if not out["ok"] and not out["error"]:
        out["error"] = req_err or "Could not reach check URL through this proxy."
    return out


def summarize_inspect_for_overview(data: dict[str, Any]) -> dict[str, Any]:
    """Flatten inspect result for a compact table (exit geo + status)."""
    ex = data.get("exit") or {}
    geo = ex.get("geo") or {}
    err = data.get("error") or ex.get("request_error") or ""
    return {
        "ok": bool(data.get("ok")),
        "exit_ip": ex.get("ip") or "",
        "country": str(geo.get("country") or ""),
        "city": str(geo.get("city") or ""),
        "latency_ms": ex.get("latency_ms"),
        "isp": str(geo.get("isp") or ""),
        "error": str(err) if err else "",
    }


def _overview_cancelled_row(line: str) -> dict[str, Any]:
    return {
        "line": line,
        "ok": False,
        "exit_ip": "",
        "country": "",
        "city": "",
        "latency_ms": None,
        "isp": "",
        "error": "cancelled",
    }


def batch_inspect_proxy_lines(
    lines: list[str],
    *,
    timeout: float,
    verify_ssl: bool | str = True,
    lookup_host_geo: bool = True,
    lookup_exit_geo: bool = True,
    max_workers: int = 4,
    progress: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> list[dict[str, Any]]:
    """
    Inspect every proxy line; returns one dict per line (same order) with keys:
    line, ok, exit_ip, country, city, latency_ms, isp, error.
    """
    n = len(lines)
    if n == 0:
        return []

    def one_line(line: str) -> dict[str, Any]:
        data = inspect_proxy_line(
            line,
            timeout=timeout,
            verify_ssl=verify_ssl,
            lookup_host_geo=lookup_host_geo,
            lookup_exit_geo=lookup_exit_geo,
        )
        s = summarize_inspect_for_overview(data)
        s["line"] = line
        return s

    if max_workers <= 1:
        out: list[dict[str, Any]] = []
        for i, line in enumerate(lines, 1):
            if cancel_event is not None and cancel_event.is_set():
                if progress:
                    progress("--- overview scan cancelled ---")
                out.extend(_overview_cancelled_row(rem) for rem in lines[i - 1 :])
                return out
            row = one_line(line)
            out.append(row)
            if progress:
                st = "OK" if row["ok"] else "FAIL"
                progress(f"[{i}/{n}] {line} {st}")
        return out

    results: list[dict[str, Any] | None] = [None] * n
    lock = threading.Lock()
    done = 0

    def probe_idx(idx: int, line: str) -> tuple[int, dict[str, Any]]:
        if cancel_event is not None and cancel_event.is_set():
            return idx, _overview_cancelled_row(line)
        return idx, one_line(line)

    with ThreadPoolExecutor(max_workers=max(1, max_workers)) as pool:
        future_map = {
            pool.submit(probe_idx, i, line): i for i, line in enumerate(lines)
        }
        for fut in as_completed(future_map):
            if cancel_event is not None and cancel_event.is_set():
                if progress:
                    progress("--- overview scan cancelled ---")
                break
            idx, row = fut.result()
            results[idx] = row
            with lock:
                done += 1
                cur = done
            if progress:
                st = "OK" if row["ok"] else "FAIL"
                progress(f"[{cur}/{n}] {row['line']} {st}")

    for i in range(n):
        if results[i] is None:
            results[i] = _overview_cancelled_row(lines[i])
    return [results[i] for i in range(n)]


def format_inspect_report(data: dict[str, Any]) -> str:
    """Human-readable multi-line summary."""
    lines: list[str] = []
    if data.get("error"):
        lines.append(f"Error: {data['error']}")
    host = data.get("host") or {}
    lines.append("— Proxy server (hostname in your line) —")
    hn = host.get("hostname")
    if hn:
        lines.append(f"  Hostname: {hn}")
        ips = host.get("ips") or []
        if ips:
            lines.append(f"  Resolved: {', '.join(ips)}")
        elif host.get("resolve_error"):
            lines.append(f"  DNS: {host['resolve_error']}")
        geo = host.get("geo")
        if geo:
            lines.extend(format_geo_lines(geo))
        elif host.get("geo_error"):
            lines.append(f"  {host['geo_error']}")
    else:
        lines.append("  (no hostname parsed)")

    lines.append("")
    lines.append("— Through proxy (what the internet sees) —")
    ex = data.get("exit") or {}
    if ex.get("ip"):
        lines.append(f"  Exit IP: {ex['ip']}")
        if ex.get("latency_ms") is not None:
            lines.append(f"  Request RTT (to ipify/httpbin): ~{ex['latency_ms']} ms")
        geo = ex.get("geo")
        if geo:
            lines.extend(format_geo_lines(geo))
        elif ex.get("geo_error"):
            lines.append(f"  {ex['geo_error']}")
    else:
        err = ex.get("request_error") or "Unknown failure"
        lines.append(f"  Could not get exit IP: {err}")

    lines.append("")
    if ex.get("ip") and host.get("ips"):
        exit_ip = ex["ip"]
        if exit_ip in host["ips"]:
            lines.append("Note: exit IP matches a resolved proxy host address (same network path).")
        else:
            lines.append(
                "Note: exit IP differs from resolved proxy host — common for "
                "residential pools or multi-hop providers."
            )
    return "\n".join(lines)
