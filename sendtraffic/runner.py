"""Process/thread orchestration — swap this for multiprocessing or distributed workers later."""

from __future__ import annotations

import argparse
import json
import logging
import random
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

from sendtraffic.config import Config
from sendtraffic.generator import TrafficGenerator
from sendtraffic.preset import load_preset_path, save_preset_path

logger = logging.getLogger(__name__)


def run_load_test(config: Config, generator: Any = None) -> None:
    """
    Run worker threads: ``transport=\"requests\"`` uses HTTP sessions;
    ``transport=\"browser\"`` uses undetected Chrome (see ``BrowserTrafficGenerator``).
    """
    if config.transport == "browser":
        from sendtraffic.browser.generator import BrowserTrafficGenerator

        gen = generator or BrowserTrafficGenerator(config)
        logger.info("Mode: browser (undetected Chrome)")
        logger.info("Target: %s", config.target_url)
        if config.total_requests_match_proxy_count:
            per = [gen.iterations_for_worker(i) for i in range(config.threads)]
            logger.info(
                "Threads: %s, proxy-matched total browser sessions: %s (per thread: %s)",
                config.threads,
                sum(per),
                per,
            )
        else:
            logger.info(
                "Threads: %s, sessions per thread: %s",
                config.threads,
                config.requests_per_thread,
            )
        logger.info(
            "humanize=%s fingerprint_rotate=%s block_trackers=%s tor=%s headless=%s",
            config.humanize_behavior,
            config.rotate_fingerprint,
            config.block_trackers,
            config.use_tor,
            config.headless,
        )
        stagger = (0.5, 2.0)
    else:
        gen = generator or TrafficGenerator(config)
        logger.info("Mode: requests")
        logger.info("Target: %s", config.target_url)
        if config.total_requests_match_proxy_count:
            per = [gen.iterations_for_worker(i) for i in range(config.threads)]
            logger.info(
                "Threads: %s, proxy-matched total iterations: %s (per thread: %s)",
                config.threads,
                sum(per),
                per,
            )
        else:
            logger.info(
                "Threads: %s, requests/thread: %s",
                config.threads,
                config.requests_per_thread,
            )
        stagger = (0.1, 0.5)

    threads: list[threading.Thread] = []
    for i in range(config.threads):
        t = threading.Thread(
            target=gen.worker,
            args=(i,),
            daemon=True,
            name=f"sendtraffic-{i}",
        )
        threads.append(t)
        t.start()
        time.sleep(random.uniform(*stagger))
    for t in threads:
        t.join()
    logger.info("Done.")

    out = config.metrics_output_path or ""
    if out.strip():
        metrics: dict[str, Any] = {}
        if hasattr(gen, "get_metrics"):
            metrics = gen.get_metrics()
        path = Path(out.strip())
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as f:
            json.dump(metrics, f, indent=2)
            f.write("\n")
        logger.info("Wrote metrics to %s", path)


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Headless load test runner (authorized targets only).",
    )
    p.add_argument(
        "--config",
        type=Path,
        metavar="PATH",
        help="Load JSON preset (from GUI save or hand-edited).",
    )
    p.add_argument(
        "--dump-preset",
        type=Path,
        metavar="PATH",
        help="Write resolved config as JSON and exit (no load test).",
    )
    p.add_argument("--target-url", type=str, default=None)
    p.add_argument(
        "--transport",
        choices=("requests", "browser"),
        default=None,
    )
    p.add_argument("--threads", type=int, default=None)
    p.add_argument("--requests-per-thread", type=int, default=None)
    p.add_argument("--delay-min", type=float, default=None)
    p.add_argument("--delay-max", type=float, default=None)
    p.add_argument("--pre-delay-min", type=float, default=None)
    p.add_argument("--pre-delay-max", type=float, default=None)
    p.add_argument("--request-timeout", type=float, default=None)
    p.add_argument("--proxy-list", type=str, default=None)
    p.add_argument("--user-agents", type=str, default=None)
    p.add_argument("--user-agent-pool-size", type=int, default=None)
    p.add_argument(
        "--validate-proxies-on-load",
        action=argparse.BooleanOptionalAction,
        default=None,
    )
    p.add_argument(
        "--match-proxy-total",
        action=argparse.BooleanOptionalAction,
        default=None,
    )
    p.add_argument("--proxy-check-url", type=str, default=None)
    p.add_argument("--proxy-check-timeout", type=float, default=None)
    p.add_argument("--tor-probability", type=float, default=None)
    p.add_argument("--file-proxy-probability", type=float, default=None)
    p.add_argument("--follow-links-probability", type=float, default=None)
    p.add_argument(
        "--allow-external-links",
        action=argparse.BooleanOptionalAction,
        default=None,
    )
    p.add_argument("--max-links-per-page", type=int, default=None)
    p.add_argument(
        "--requests-sticky-identity",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Per worker: fixed UA + Accept-Language + behavior (HTTP transport).",
    )
    p.add_argument(
        "--requests-sticky-proxy-per-worker",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Per worker: same file proxy (thread %% len(proxies)); Tor unchanged.",
    )
    p.add_argument(
        "--requests-lognormal-delays",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Log-normal think-time delays for HTTP (clamped).",
    )
    p.add_argument(
        "--requests-lognormal-sigma",
        type=float,
        default=None,
        metavar="SIGMA",
        help="Log-space std dev for HTTP lognormal delays (default 0.5).",
    )
    p.add_argument(
        "--requests-lognormal-delay-cap",
        type=float,
        default=None,
        metavar="SEC",
        help="Max seconds for a single HTTP lognormal delay draw.",
    )
    p.add_argument(
        "--insecure",
        action="store_true",
        help="Disable TLS verification for requests (debug only).",
    )
    p.add_argument(
        "--ca-bundle",
        type=str,
        default=None,
        metavar="PATH",
        help="Path to PEM CA bundle (implies TLS verify on).",
    )
    p.add_argument(
        "--headless",
        action=argparse.BooleanOptionalAction,
        default=None,
    )
    p.add_argument(
        "--humanize",
        action=argparse.BooleanOptionalAction,
        default=None,
    )
    p.add_argument(
        "--rotate-fingerprint",
        action=argparse.BooleanOptionalAction,
        default=None,
    )
    p.add_argument(
        "--block-trackers",
        action=argparse.BooleanOptionalAction,
        default=None,
    )
    p.add_argument(
        "--browser-use-tor",
        action=argparse.BooleanOptionalAction,
        default=None,
    )
    p.add_argument("--browser-delay-min", type=float, default=None)
    p.add_argument("--browser-delay-max", type=float, default=None)
    p.add_argument("--browser-init-min", type=float, default=None)
    p.add_argument("--browser-init-max", type=float, default=None)
    p.add_argument("--browser-session-floor", type=int, default=None)
    p.add_argument("--browser-session-cap", type=int, default=None)
    p.add_argument("--tor-renew-probability", type=float, default=None)
    p.add_argument("--tor-renew-probability-browser", type=float, default=None)
    p.add_argument("--tor-control-port", type=int, default=None)
    p.add_argument("--chrome-version", type=int, default=None)
    p.add_argument("--chromedriver-path", type=str, default=None)
    p.add_argument("--chrome-browser-path", type=str, default=None)
    p.add_argument("--metrics-json", type=str, default=None)
    p.add_argument(
        "--proxy-load-validation-workers",
        type=int,
        default=None,
        metavar="N",
        help="Parallel workers when validating proxies on file load (default from preset or 32).",
    )
    p.add_argument("--browser-start-url", type=str, default=None)
    p.add_argument("--browser-reading-min", type=float, default=None)
    p.add_argument("--browser-reading-max", type=float, default=None)
    p.add_argument(
        "--browser-scroll-style",
        choices=("profile", "percentiles"),
        default=None,
    )
    p.add_argument("--browser-latency-ms-min", type=float, default=None)
    p.add_argument("--browser-latency-ms-max", type=float, default=None)
    p.add_argument("--browser-timing-jitter", type=float, default=None)
    p.add_argument("--browser-user-data-dir", type=str, default=None)
    p.add_argument("--browser-user-data-parent", type=str, default=None)
    p.add_argument("--browser-referrer-probability", type=float, default=None)
    p.add_argument(
        "--browser-internal-links-only",
        action=argparse.BooleanOptionalAction,
        default=None,
    )
    p.add_argument("--browser-mobile-ua-probability", type=float, default=None)
    p.add_argument(
        "--browser-canvas-noise",
        action=argparse.BooleanOptionalAction,
        default=None,
    )
    return p


def config_from_parsed_args(args: argparse.Namespace, base: Config) -> Config:
    kw: dict[str, Any] = {}
    if args.target_url is not None:
        kw["target_url"] = args.target_url
    if args.transport is not None:
        kw["transport"] = args.transport
    if args.threads is not None:
        kw["threads"] = args.threads
    if args.requests_per_thread is not None:
        kw["requests_per_thread"] = args.requests_per_thread
    if args.delay_min is not None or args.delay_max is not None:
        lo, hi = base.delay_range_sec
        kw["delay_range_sec"] = (
            args.delay_min if args.delay_min is not None else lo,
            args.delay_max if args.delay_max is not None else hi,
        )
    if args.pre_delay_min is not None or args.pre_delay_max is not None:
        lo, hi = base.pre_request_delay_sec
        kw["pre_request_delay_sec"] = (
            args.pre_delay_min if args.pre_delay_min is not None else lo,
            args.pre_delay_max if args.pre_delay_max is not None else hi,
        )
    if args.request_timeout is not None:
        kw["request_timeout_sec"] = args.request_timeout
    if args.proxy_list is not None:
        kw["proxy_list_path"] = args.proxy_list
    if args.user_agents is not None:
        kw["user_agents_path"] = args.user_agents
    if args.user_agent_pool_size is not None:
        kw["user_agent_pool_size"] = args.user_agent_pool_size
    if args.validate_proxies_on_load is not None:
        kw["validate_proxies_on_load"] = args.validate_proxies_on_load
    if args.match_proxy_total is not None:
        kw["total_requests_match_proxy_count"] = args.match_proxy_total
    if args.proxy_check_url is not None:
        kw["proxy_check_url"] = args.proxy_check_url
    if args.proxy_check_timeout is not None:
        kw["proxy_check_timeout_sec"] = args.proxy_check_timeout
    if args.tor_probability is not None:
        kw["tor_probability"] = args.tor_probability
    if args.file_proxy_probability is not None:
        kw["use_file_proxy_probability"] = args.file_proxy_probability
    if args.follow_links_probability is not None:
        kw["follow_links_probability"] = args.follow_links_probability
    if args.allow_external_links is not None:
        kw["allow_external_links"] = args.allow_external_links
    if args.max_links_per_page is not None:
        kw["max_links_per_page"] = args.max_links_per_page
    if args.requests_sticky_identity is not None:
        kw["requests_sticky_client_identity"] = args.requests_sticky_identity
    if args.requests_sticky_proxy_per_worker is not None:
        kw["requests_sticky_proxy_per_worker"] = args.requests_sticky_proxy_per_worker
    if args.requests_lognormal_delays is not None:
        kw["requests_lognormal_delays"] = args.requests_lognormal_delays
    if args.requests_lognormal_sigma is not None:
        kw["requests_lognormal_sigma"] = max(0.01, args.requests_lognormal_sigma)
    if args.requests_lognormal_delay_cap is not None:
        kw["requests_lognormal_delay_cap_sec"] = max(0.1, args.requests_lognormal_delay_cap)

    ssl_v: bool | str | None = None
    if args.insecure:
        ssl_v = False
    elif args.ca_bundle:
        ssl_v = args.ca_bundle
    if ssl_v is not None:
        kw["requests_ssl_verify"] = ssl_v

    if args.headless is not None:
        kw["headless"] = args.headless
    if args.humanize is not None:
        kw["humanize_behavior"] = args.humanize
    if args.rotate_fingerprint is not None:
        kw["rotate_fingerprint"] = args.rotate_fingerprint
    if args.block_trackers is not None:
        kw["block_trackers"] = args.block_trackers
    if args.browser_use_tor is not None:
        kw["use_tor"] = args.browser_use_tor
    if args.browser_delay_min is not None or args.browser_delay_max is not None:
        lo, hi = base.browser_delay_range_sec
        kw["browser_delay_range_sec"] = (
            args.browser_delay_min if args.browser_delay_min is not None else lo,
            args.browser_delay_max if args.browser_delay_max is not None else hi,
        )
    if args.browser_init_min is not None or args.browser_init_max is not None:
        lo, hi = base.browser_initial_pause_range_sec
        kw["browser_initial_pause_range_sec"] = (
            args.browser_init_min if args.browser_init_min is not None else lo,
            args.browser_init_max if args.browser_init_max is not None else hi,
        )
    if args.browser_session_floor is not None:
        kw["browser_session_floor_sec"] = args.browser_session_floor
    if args.browser_session_cap is not None:
        kw["browser_session_cap_sec"] = args.browser_session_cap
    if args.tor_renew_probability is not None:
        kw["tor_renew_probability"] = args.tor_renew_probability
    if args.tor_renew_probability_browser is not None:
        kw["tor_renew_probability_browser"] = args.tor_renew_probability_browser
    if args.tor_control_port is not None:
        kw["tor_control_port"] = args.tor_control_port
    if args.chrome_version is not None:
        kw["chrome_version_main"] = args.chrome_version
    if args.chromedriver_path is not None:
        kw["chrome_driver_executable_path"] = args.chromedriver_path or None
    if args.chrome_browser_path is not None:
        kw["chrome_browser_executable_path"] = args.chrome_browser_path or None
    if args.metrics_json is not None:
        kw["metrics_output_path"] = args.metrics_json.strip() or None
    if args.proxy_load_validation_workers is not None:
        kw["proxy_load_validation_workers"] = max(1, args.proxy_load_validation_workers)
    if args.browser_start_url is not None:
        kw["browser_start_url"] = args.browser_start_url
    if args.browser_reading_min is not None or args.browser_reading_max is not None:
        lo, hi = base.browser_reading_time_sec
        kw["browser_reading_time_sec"] = (
            args.browser_reading_min
            if args.browser_reading_min is not None
            else lo,
            args.browser_reading_max
            if args.browser_reading_max is not None
            else hi,
        )
    if args.browser_scroll_style is not None:
        kw["browser_scroll_style"] = args.browser_scroll_style
    if args.browser_latency_ms_min is not None or args.browser_latency_ms_max is not None:
        lo, hi = base.browser_extra_latency_ms
        kw["browser_extra_latency_ms"] = (
            args.browser_latency_ms_min
            if args.browser_latency_ms_min is not None
            else lo,
            args.browser_latency_ms_max
            if args.browser_latency_ms_max is not None
            else hi,
        )
    if args.browser_timing_jitter is not None:
        kw["browser_timing_jitter_sec"] = max(0.0, args.browser_timing_jitter)
    if args.browser_user_data_dir is not None:
        kw["browser_user_data_dir"] = args.browser_user_data_dir or None
    if args.browser_user_data_parent is not None:
        kw["browser_user_data_parent_dir"] = args.browser_user_data_parent or None
    if args.browser_referrer_probability is not None:
        kw["browser_referrer_probability"] = max(
            0.0, min(1.0, args.browser_referrer_probability)
        )
    if args.browser_internal_links_only is not None:
        kw["browser_internal_links_only"] = args.browser_internal_links_only
    if args.browser_mobile_ua_probability is not None:
        kw["browser_mobile_ua_probability"] = max(
            0.0, min(1.0, args.browser_mobile_ua_probability)
        )
    if args.browser_canvas_noise is not None:
        kw["browser_canvas_noise"] = args.browser_canvas_noise

    return replace(base, **kw) if kw else base


def main(argv: list[str] | None = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s %(message)s",
    )
    args = build_arg_parser().parse_args(argv)
    cfg = Config()
    if args.config is not None:
        cfg = load_preset_path(args.config)
    cfg = config_from_parsed_args(args, cfg)

    if args.dump_preset is not None:
        save_preset_path(args.dump_preset, cfg)
        logger.info("Wrote preset to %s", args.dump_preset)
        return 0

    run_load_test(cfg)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
