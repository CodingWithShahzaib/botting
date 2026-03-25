"""Tests for sendtraffic (unit + optional network integration)."""

from __future__ import annotations

import os

import pytest

from sendtraffic.config import Config
from sendtraffic.preset import load_preset_path, save_preset_path
from sendtraffic.free_proxy_list_net import parse_proxy_table
from sendtraffic.hide_mn_proxy_list import (
    format_proxy_line,
    parse_hide_mn_proxy_table,
    parse_speed_ms,
)
from sendtraffic.browser.fingerprints import generate_browser_fingerprints
from sendtraffic.generator import TrafficGenerator, split_total_across_threads
from sendtraffic.http_profiles import (
    build_navigation_headers,
    fingerprint_row_from_user_agent,
)
from sendtraffic.proxy import (
    load_proxy_list_from_file,
    normalize_proxy_for_requests,
    requests_proxy_url_to_chrome,
)
from sendtraffic.proxy_scrape_util import partition_proxy_lines
from sendtraffic.ssl_util import requests_verify
from sendtraffic.urls import target_origin


def test_normalize_proxy_adds_http_scheme() -> None:
    d = normalize_proxy_for_requests("127.0.0.1:8080")
    assert d is not None
    assert d["http"] == "http://127.0.0.1:8080"
    assert d["https"] == d["http"]


def test_normalize_proxy_socks5_becomes_socks5h() -> None:
    d = normalize_proxy_for_requests("socks5://127.0.0.1:9050")
    assert d is not None
    assert d["http"].startswith("socks5h://")


def test_normalize_proxy_empty() -> None:
    assert normalize_proxy_for_requests("") is None
    assert normalize_proxy_for_requests("   ") is None


def test_partition_proxy_lines_orders_and_classifies(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    def fake_check(
        pd: dict, url: str, timeout: float, *, verify: object, connect_timeout: object = None
    ) -> bool:
        calls.append(pd["http"])
        return "9.9.9.9" in pd["http"]

    monkeypatch.setattr(
        "sendtraffic.proxy_scrape_util.check_proxy_works", fake_check
    )

    lines = ["1.1.1.1:80", "not a proxy", "9.9.9.9:3128"]
    valid, invalid = partition_proxy_lines(
        lines,
        check_url="https://example.com/",
        check_timeout=1.0,
        verify=True,
        workers=1,
    )
    assert valid == ["9.9.9.9:3128"]
    assert invalid == ["1.1.1.1:80", "not a proxy"]
    assert len(calls) == 3


def test_requests_proxy_url_to_chrome() -> None:
    assert requests_proxy_url_to_chrome("socks5h://h:1") == "socks5://h:1"
    assert requests_proxy_url_to_chrome("http://x") == "http://x"


def test_target_origin() -> None:
    assert target_origin("https://example.com/path?q=1") == "https://example.com/"
    assert target_origin("noscheme") == "noscheme/"


def test_requests_verify_false() -> None:
    assert requests_verify(False) is False


def test_requests_verify_true_points_at_existing_bundle() -> None:
    bundle = requests_verify(True)
    assert isinstance(bundle, str)
    assert os.path.isfile(bundle)


def test_split_total_across_threads() -> None:
    assert split_total_across_threads(12, 4) == [3, 3, 3, 3]
    assert split_total_across_threads(10, 4) == [3, 3, 2, 2]
    assert split_total_across_threads(2, 4) == [1, 1, 0, 0]
    assert split_total_across_threads(0, 3) == [0, 0, 0]
    assert split_total_across_threads(1, 1) == [1]
    assert split_total_across_threads(5, 2) == [3, 2]


def test_preset_roundtrip_json(tmp_path) -> None:
    c = Config(
        target_url="https://example.org/",
        threads=3,
        metrics_output_path="metrics-out.json",
        proxy_load_validation_workers=16,
    )
    path = tmp_path / "preset.json"
    save_preset_path(path, c)
    c2 = load_preset_path(path)
    assert c2.target_url == c.target_url
    assert c2.threads == 3
    assert c2.metrics_output_path == "metrics-out.json"
    assert c2.proxy_load_validation_workers == 16


def test_load_proxy_list_uses_partition_when_validating(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    calls: list[tuple[list[str], int]] = []

    def fake_partition(
        lines,
        *,
        check_url,
        check_timeout,
        check_connect_timeout=0.0,
        verify,
        workers,
        progress=None,
        cancel_event=None,
    ):
        calls.append((list(lines), workers))
        return [lines[0]], [lines[1]]

    monkeypatch.setattr(
        "sendtraffic.proxy_scrape_util.partition_proxy_lines",
        fake_partition,
    )
    p = tmp_path / "proxies.txt"
    p.write_text("1.1.1.1:80\n2.2.2.2:80\n", encoding="utf-8")
    cfg = Config(
        proxy_list_path=str(p),
        validate_proxies_on_load=True,
        proxy_load_validation_workers=8,
    )
    out = load_proxy_list_from_file(cfg)
    assert len(calls) == 1
    assert calls[0][1] == 2
    assert len(out) == 1
    assert "1.1.1.1" in out[0]["http"]


def test_config_has_ssl_and_tor_fields() -> None:
    c = Config()
    assert hasattr(c, "requests_ssl_verify")
    assert hasattr(c, "tor_probability")
    assert hasattr(c, "total_requests_match_proxy_count")
    assert c.transport in ("requests", "browser")


def test_parse_hide_mn_proxy_table_and_formats() -> None:
    html = """
    <table><tr>
    <td>IP address</td><td>Port</td><td>Country</td><td>Speed</td><td>Type</td><td>Anonymity</td><td>Update</td>
    </tr><tr>
    <td>1.1.1.1</td><td>80</td><td>US</td><td>60 ms</td><td>HTTP</td><td>no</td><td>1 min</td>
    </tr><tr>
    <td>2.2.2.2</td><td>1080</td><td></td><td>100 ms</td><td>SOCKS4, SOCKS5</td><td>High</td><td>2 min</td>
    </tr></table>
    """
    rows = parse_hide_mn_proxy_table(html)
    assert len(rows) == 2
    assert rows[0].proxy_line() == "1.1.1.1:80"
    assert rows[1].proxy_line() == "socks5://2.2.2.2:1080"
    assert format_proxy_line("x", "1", "SOCKS4") == "socks4://x:1"
    assert parse_speed_ms("2140 ms") == 2140


def test_parse_free_proxy_list_net_table() -> None:
    html = """
    <html><body><div class="table-responsive fpl-list">
    <table class="table"><thead><tr><th>IP Address</th></tr></thead>
    <tbody>
    <tr><td>1.2.3.4</td><td>8080</td><td>US</td><td>United States</td>
    <td>elite proxy</td><td>no</td><td>yes</td><td>1 min ago</td></tr>
    </tbody></table></div></body></html>
    """
    rows = parse_proxy_table(html)
    assert len(rows) == 1
    assert rows[0].as_host_port() == "1.2.3.4:8080"
    assert rows[0].https == "yes"


def test_proxy_txt_loads_smoke() -> None:
    """Parse project root proxy.txt without live proxy checks (default config validates)."""
    root = os.path.dirname(os.path.dirname(__file__))
    path = os.path.join(root, "proxy.txt")
    if not os.path.isfile(path):
        pytest.skip("proxy.txt not present")
    cfg = Config(
        proxy_list_path=path,
        validate_proxies_on_load=False,
    )
    proxies = load_proxy_list_from_file(cfg)
    assert len(proxies) >= 1
    assert proxies[0]["http"].startswith("http://")
    assert proxies[0]["https"] == proxies[0]["http"]


def test_fingerprint_row_from_user_agent_windows_chrome() -> None:
    ua = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    )
    row = fingerprint_row_from_user_agent(ua)
    assert row["platform"] == "Win32"
    assert "en-US" in row["accept_language"] or "en-GB" in row["accept_language"]


def test_new_requests_client_identity_matches_derived_row() -> None:
    cfg = Config(validate_proxies_on_load=False)
    gen = TrafficGenerator(cfg)
    ident = gen.new_requests_client_identity()
    assert ident.user_agent
    expected = fingerprint_row_from_user_agent(ident.user_agent)
    assert ident.fingerprint_row["platform"] == expected["platform"]
    assert ident.fingerprint_row["accept_language"] == expected["accept_language"]


def test_fingerprint_row_from_user_agent_android_chrome() -> None:
    ua = (
        "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36"
    )
    row = fingerprint_row_from_user_agent(ua)
    assert row["platform"] == "Linux armv8l"
    assert row["locale_lang"]


def test_build_navigation_headers_android_chromium_client_hints() -> None:
    base = {"Accept": "text/html"}
    ua = (
        "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36"
    )
    row = fingerprint_row_from_user_agent(ua)
    h = build_navigation_headers(
        base,
        user_agent=ua,
        fingerprint_row=row,
        referer="https://example.com/",
        sec_fetch_site="none",
    )
    assert "Sec-CH-UA" in h
    assert h["Sec-CH-UA-Mobile"] == "?1"
    assert "Android" in h["Sec-CH-UA-Platform"]


def test_build_navigation_headers_chromium_aligns_client_hints() -> None:
    base = {"Accept": "text/html"}
    ua = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    )
    h = build_navigation_headers(
        base,
        user_agent=ua,
        fingerprint_row={"platform": "Win32", "accept_language": "en-US,en;q=0.9"},
        referer="https://example.com/",
        sec_fetch_site="none",
    )
    assert "Sec-CH-UA" in h
    assert "131" in h["Sec-CH-UA"]
    assert h["Sec-CH-UA-Mobile"] == "?0"
    assert "Windows" in h["Sec-CH-UA-Platform"]
    assert "en-US" in h["Accept-Language"]


def test_build_navigation_headers_firefox_omits_client_hints() -> None:
    base = {"Accept": "text/html"}
    ua = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:109.0) "
        "Gecko/20100101 Firefox/115.0"
    )
    h = build_navigation_headers(
        base,
        user_agent=ua,
        fingerprint_row={"platform": "Win32", "accept_language": "de-DE,de;q=0.9"},
        referer="https://example.org/",
        sec_fetch_site="cross-site",
    )
    assert "Sec-CH-UA" not in h
    assert "de-DE" in h["Accept-Language"]


def test_browser_fingerprints_locale_matches_timezone() -> None:
    fps = generate_browser_fingerprints(20)
    for fp in fps:
        assert "locale_lang" in fp
        assert "navigator_languages" in fp
        tz = fp["timezone"]
        if tz == "Asia/Tokyo":
            assert fp["locale_lang"] == "ja-JP"
            assert "ja-JP" in fp["navigator_languages"]


def test_http_throttle_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    cfg = Config(
        validate_proxies_on_load=False,
        requests_throttle_max_retries=2,
        requests_throttle_backoff_cap_sec=0.01,
    )
    gen = TrafficGenerator(cfg)
    seq = [429, 503, 200]

    def fake_get(*_a, **_k):
        return SimpleNamespace(
            status_code=seq.pop(0),
            headers={},
        )

    monkeypatch.setattr("sendtraffic.generator.requests.get", fake_get)
    r = gen._http_request_with_throttle(
        None,
        "GET",
        "https://example.com/",
        headers={},
        proxies=None,
    )
    assert r.status_code == 200
    assert seq == []


@pytest.mark.integration
def test_traffic_generator_make_request_httpbin() -> None:
    cfg = Config(
        target_url="https://httpbin.org/get",
        validate_proxies_on_load=False,
        tor_probability=0.0,
        use_file_proxy_probability=0.0,
        pre_request_delay_sec=(0.01, 0.02),
        delay_range_sec=(0.01, 0.02),
    )
    gen = TrafficGenerator(cfg)
    code, seq = gen.make_request()
    assert code == 200
    assert seq >= 1


def test_proxy_hostname_from_line() -> None:
    from sendtraffic.proxy_overview import proxy_hostname_from_line

    assert proxy_hostname_from_line("1.2.3.4:8080") == "1.2.3.4"
    assert proxy_hostname_from_line("http://user:pass@example.com:3128") == "example.com"
    assert proxy_hostname_from_line("socks5://127.0.0.1:9050") == "127.0.0.1"


def test_inspect_proxy_line_invalid() -> None:
    from sendtraffic.proxy_overview import inspect_proxy_line

    r = inspect_proxy_line(
        "   ",
        timeout=5.0,
        verify_ssl=True,
        lookup_host_geo=False,
        lookup_exit_geo=False,
    )
    assert r["ok"] is False
    assert r["error"]


def test_summarize_inspect_for_overview() -> None:
    from sendtraffic.proxy_overview import summarize_inspect_for_overview

    s = summarize_inspect_for_overview(
        {
            "ok": True,
            "error": None,
            "exit": {
                "ip": "8.8.8.8",
                "latency_ms": 100.0,
                "request_error": None,
                "geo": {"country": "US", "city": "X", "isp": "Google"},
                "geo_error": None,
            },
            "host": {},
        }
    )
    assert s["ok"] is True
    assert s["exit_ip"] == "8.8.8.8"
    assert s["country"] == "US"


def test_inspect_report_table_rows() -> None:
    from sendtraffic.proxy_overview import inspect_report_table_rows

    rows = inspect_report_table_rows(
        {
            "ok": True,
            "error": None,
            "exit": {
                "ip": "1.1.1.1",
                "latency_ms": 10.0,
                "request_error": None,
                "geo": {"country": "X", "countryCode": "XX"},
                "geo_error": None,
            },
            "host": {
                "hostname": "h.example.com",
                "ips": ["1.1.1.1"],
                "resolve_error": None,
                "geo": None,
                "geo_error": None,
            },
        },
        proxy_line="http://h.example.com:80",
    )
    labels = [r[0] for r in rows]
    assert "Proxy line" in labels
    assert "Exit IP" in labels
    assert any(r[0] == "— Exit (through proxy) —" and r[1] is None for r in rows)


def test_lines_host_port_scheme() -> None:
    from sendtraffic.extra_proxy_list_sources import lines_host_port_scheme

    body = "  1.2.3.4:8080\n# c\nsocks5://a:1\n[2001:db8::1]:443\nbad\n"
    out = lines_host_port_scheme(body, "http")
    assert "http://1.2.3.4:8080" in out
    assert "socks5://a:1" not in out
    assert "http://[2001:db8::1]:443" in out


def test_lines_from_geonode_json() -> None:
    from sendtraffic.extra_proxy_list_sources import lines_from_geonode_json

    raw = '{"data":[{"ip":"10.0.0.1","port":"1080","protocols":["socks5"]}]}'
    assert lines_from_geonode_json(raw) == []
    raw_mixed = (
        '{"data":[{"ip":"10.0.0.1","port":"80","protocols":["socks5","https"]}]}'
    )
    assert lines_from_geonode_json(raw_mixed) == ["https://10.0.0.1:80"]


def test_lines_from_proxyscan_json() -> None:
    from sendtraffic.extra_proxy_list_sources import lines_from_proxyscan_json

    raw = '[{"Ip":"1.1.1.1","Port":80,"Type":"HTTP"},{"ip":"2.2.2.2","port":"1080","type":"SOCKS5"}]'
    lines = lines_from_proxyscan_json(raw)
    assert "http://1.1.1.1:80" in lines
    assert "socks5://2.2.2.2:1080" not in lines
