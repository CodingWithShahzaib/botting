"""Runtime configuration for load generation."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal


@dataclass
class Config:
    """transport: ``\"requests\"`` (HTTP client) or ``\"browser\"`` (undetected Chrome)."""

    transport: Literal["requests", "browser"] = "requests"
    target_url: str = "https://example.com"
    threads: int = 10
    requests_per_thread: int = 100
    delay_range_sec: tuple[float, float] = (1.0, 5.0)
    pre_request_delay_sec: tuple[float, float] = (0.5, 2.0)
    request_timeout_sec: float = 10.0
    proxy_list_path: str = "proxies.txt"
    user_agents_path: str = "user_agents.json"
    user_agent_pool_size: int = 1000
    validate_proxies_on_load: bool = True
    # When True, each worker runs a share of len(proxy list) iterations (requests)
    # or len(browser proxy URLs) sessions so total ≈ proxy count, not threads×per-thread.
    total_requests_match_proxy_count: bool = False
    proxy_check_url: str = "https://httpbin.org/ip"
    proxy_check_timeout_sec: float = 5.0
    # 0 = derive a short connect timeout from ``proxy_check_timeout_sec`` (fail fast).
    proxy_check_connect_timeout_sec: float = 0.0
    # Use 0.0 when Tor is not running (avoids SOCKS connection refused).
    tor_probability: float = 0.0
    tor_proxies: dict[str, str] = field(
        default_factory=lambda: {
            "http": "socks5h://127.0.0.1:9050",
            "https": "socks5h://127.0.0.1:9050",
        }
    )
    tor_control_port: int = 9051
    tor_renew_probability: float = 0.1
    use_file_proxy_probability: float = 0.7
    follow_links_probability: float = 0.3
    allow_external_links: bool = False
    max_links_per_page: int = 20

    # requests TLS: True = certifi CA bundle (fixes many Windows SSL errors).
    # False = insecure (debug only). str = path to PEM bundle.
    requests_ssl_verify: bool | str = True
    # One Session per worker (keep-alive, cookie jar) for more browser-like HTTP.
    requests_use_worker_session: bool = True
    # On 429/503: sleep from Retry-After or exponential backoff, then retry (0 = no retries).
    requests_throttle_max_retries: int = 3
    # Max seconds to wait for a single throttle backoff (after parsing Retry-After).
    requests_throttle_backoff_cap_sec: float = 120.0
    # Per worker: same UA, Accept-Language, Sec-CH alignment, and behavior profile.
    requests_sticky_client_identity: bool = False
    # Per worker: fixed file proxy index (thread_index % len(proxies)); Tor path unchanged.
    requests_sticky_proxy_per_worker: bool = False
    # Use log-normal delays for HTTP think-time (clamped); uniform if False.
    requests_lognormal_delays: bool = False
    # Lognormal sigma (log-space std dev); typical 0.35–0.65.
    requests_lognormal_sigma: float = 0.5
    # Upper bound (seconds) for any single lognormal delay draw.
    requests_lognormal_delay_cap_sec: float = 30.0

    # --- Browser (undetected-chromedriver) — mirrors 2ndgenbot-style options ---
    headless: bool = False
    humanize_behavior: bool = True
    rotate_fingerprint: bool = True
    # When True, disables GPU/WebGL paths in Chrome; WebGL fingerprint shims in driver_factory
    # are skipped so values stay consistent. Turn off for WebGL vendor/renderer injection tests.
    block_trackers: bool = True
    # If True, adds --disable-web-security and --allow-running-insecure-content (local mixed-content
    # debugging only). Default False for realistic HTTPS behavior on authorized targets.
    browser_disable_web_security: bool = False
    # If True, browser uses Tor SOCKS5 (127.0.0.1:9050) instead of file proxies.
    use_tor: bool = False
    browser_delay_range_sec: tuple[float, float] = (3.0, 10.0)
    browser_initial_pause_range_sec: tuple[float, float] = (2.0, 5.0)
    browser_session_floor_sec: int = 10
    browser_session_cap_sec: int = 600
    tor_renew_probability_browser: float = 0.1
    chrome_version_main: int | None = None
    chrome_driver_executable_path: str | None = None
    # google-chrome / Chromium / Chrome-for-Testing — not the same as chromedriver.exe
    chrome_browser_executable_path: str | None = None
    # If set, ``run_load_test`` writes request/session counters JSON after workers finish.
    metrics_output_path: str | None = None
    # Parallel workers when validating proxies on file load (HTTP checks only).
    proxy_load_validation_workers: int = 32

    # --- Browser session realism (authorized testing only) ---
    # First navigation URL; empty string means use ``target_url``.
    browser_start_url: str = ""
    # Simulated reading time on the landing page before deeper browsing (seconds).
    browser_reading_time_sec: tuple[float, float] = (15.0, 60.0)
    # ``profile``: use each behavior profile's scroll_behavior. ``percentiles``: 25/50/75 pauses.
    browser_scroll_style: Literal["profile", "percentiles"] = "profile"
    # Extra synthetic delay before/after navigations (milliseconds); (0,0) disables.
    browser_extra_latency_ms: tuple[float, float] = (0.0, 0.0)
    # Uniform jitter (seconds) added to random sleeps in the browser loop (0 = off).
    browser_timing_jitter_sec: float = 0.25
    # Persistent Chrome profile directory (cookies/cache). Authorized targets only.
    browser_user_data_dir: str | None = None
    # If set and ``browser_user_data_dir`` is None, each session uses a unique subfolder here.
    browser_user_data_parent_dir: str | None = None
    # Probability [0,1] to send a search-engine Referer on the first document request (CDP).
    browser_referrer_probability: float = 0.0
    # Prefer same-host links during humanized browsing (recommended).
    browser_internal_links_only: bool = True
    # Probability [0,1] to pick a mobile/tablet User-Agent instead of the JSON pool.
    browser_mobile_ua_probability: float = 0.0
    # Optional local canvas toDataURL noise (testing variance, not anti-detection).
    browser_canvas_noise: bool = False
    browser_allow_double_click: bool = False
    browser_allow_right_click: bool = False
    browser_allow_form_interaction: bool = False
    browser_allow_media_interaction: bool = False
    # Dispatch scroll/resize/mousemove on document at low rate (SPAs you control).
    browser_dispatch_dom_events: bool = False
