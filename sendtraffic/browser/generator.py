"""Threaded undetected-Chrome sessions (2ndgenbot-style flow)."""

from __future__ import annotations

import logging
import random
import shutil
import threading
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse
from typing import Any
from uuid import uuid4

from fake_useragent import UserAgent
from selenium.common.exceptions import InvalidSessionIdException, WebDriverException
from stem import Signal
from stem.control import Controller

from sendtraffic.browser.driver_factory import create_undetected_chrome
from sendtraffic.browser.fingerprints import generate_browser_fingerprints
from sendtraffic.http_profiles import align_browser_fingerprint_to_user_agent
from sendtraffic.browser.interaction import random_browsing_behavior
from sendtraffic.browser.profiles import generate_browser_behavior_profiles
from sendtraffic.browser.timing import jittered_sleep
from sendtraffic.browser.url_helpers import pick_browser_referrer_url
from sendtraffic.config import Config
from sendtraffic.generator import split_total_across_threads
from sendtraffic.proxy import load_browser_proxy_urls
from sendtraffic.user_agents import load_or_create_user_agent_pool

logger = logging.getLogger(__name__)


def _proxy_endpoint_for_log(proxy_url: str | None) -> str:
    """Host:port (and scheme) only — omit userinfo for logs."""
    if not proxy_url:
        return "direct"
    try:
        u = urlparse(proxy_url)
        host = (u.hostname or "").strip()
        if not host:
            return "direct"
        scheme = (u.scheme or "http").lower()
        if u.port:
            return f"{scheme}://{host}:{u.port}"
        return f"{scheme}://{host}"
    except Exception:
        return "(unparseable)"


def _chrome_transient_net_error(msg: str) -> bool:
    """Common Chrome/proxy failures where a full Python traceback adds little value."""
    m = msg.lower()
    return any(
        n in m
        for n in (
            "err_tunnel_connection_failed",
            "err_connection_closed",
            "err_proxy_connection_failed",
            "err_connection_reset",
            "err_name_not_resolved",
            "err_timed_out",
            "timeout",
            "net::err_",
        )
    )


def _session_gone(exc: BaseException) -> bool:
    """Browser closed or DevTools link dropped (OOM, proxy kill, user closed window)."""
    if isinstance(exc, InvalidSessionIdException):
        return True
    if isinstance(exc, WebDriverException):
        low = str(exc).lower()
        return "invalid session" in low or "not connected to devtools" in low
    return False


class BrowserTrafficGenerator:
    def __init__(self, config: Config | None = None):
        self.config = config or Config()
        self._ua = UserAgent()
        self._lock = threading.Lock()
        self._request_count = 0
        self._proxy_urls = (
            [] if self.config.use_tor else load_browser_proxy_urls(self.config)
        )
        self.user_agents = load_or_create_user_agent_pool(
            self.config.user_agents_path,
            self.config.user_agent_pool_size,
            self._ua,
        )
        self.fingerprints = generate_browser_fingerprints()
        self.behavior_profiles = generate_browser_behavior_profiles()
        self._cancel = threading.Event()
        self._metrics: dict[str, Any] = {
            "transport": "browser",
            "sessions_ok": 0,
            "sessions_fail": 0,
            "navigation_errors": 0,
        }

    def get_metrics(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._metrics)

    def cancel(self) -> None:
        self._cancel.set()

    def reset_cancel(self) -> None:
        self._cancel.clear()

    def _next_id(self) -> int:
        with self._lock:
            self._request_count += 1
            return self._request_count

    def _pick_proxy_url(self) -> str | None:
        if self.config.use_tor:
            return "socks5://127.0.0.1:9050"
        if not self._proxy_urls:
            return None
        return random.choice(self._proxy_urls)

    def _pick_fingerprint(self) -> dict:
        if self.config.rotate_fingerprint:
            return random.choice(self.fingerprints)
        return self.fingerprints[0]

    def _try_renew_tor(self) -> None:
        try:
            with Controller.from_port(port=self.config.tor_control_port) as ctrl:
                ctrl.authenticate()
                ctrl.signal(Signal.NEWNYM)
        except Exception as e:
            logger.debug("Tor NEWNYM skipped: %s", e)

    def _pick_behavior(self):
        return random.choice(self.behavior_profiles)

    def _pick_browser_user_agent(self) -> str:
        cfg = self.config
        p = max(0.0, min(1.0, cfg.browser_mobile_ua_probability))
        if random.random() < p:
            try:
                mobile_ua = UserAgent(platforms=["mobile", "tablet"])
                return mobile_ua.random
            except Exception:
                logger.debug("Mobile User-Agent fallback to pool")
        return random.choice(self.user_agents)

    def _synthetic_latency(self) -> None:
        lo, hi = self.config.browser_extra_latency_ms
        if hi <= 0 and lo <= 0:
            return
        if hi < lo:
            lo, hi = hi, lo
        ms = random.uniform(lo, hi)
        time.sleep(max(0.0, ms / 1000.0))

    def _profile_dir_for_session(self) -> tuple[str | None, Path | None]:
        """Returns (override for create_undetected_chrome, ephemeral path to delete)."""
        cfg = self.config
        if cfg.browser_user_data_dir and str(cfg.browser_user_data_dir).strip():
            return None, None
        parent = cfg.browser_user_data_parent_dir
        if parent and str(parent).strip():
            ep = Path(str(parent).strip()) / f"sendtraffic_{uuid4().hex}"
            ep.mkdir(parents=True, exist_ok=True)
            return str(ep.resolve()), ep
        return None, None

    def make_request(self) -> None:
        req_id = self._next_id()
        cfg = self.config
        behavior = self._pick_behavior()

        if cfg.use_tor and random.random() < cfg.tor_renew_probability_browser:
            self._try_renew_tor()

        ua = self._pick_browser_user_agent()
        fp = dict(self._pick_fingerprint())
        align_browser_fingerprint_to_user_agent(fp, ua)
        proxy = self._pick_proxy_url()
        ud_override, ephemeral_profile = self._profile_dir_for_session()

        driver = create_undetected_chrome(
            cfg, ua, fp, proxy, user_data_dir_override=ud_override
        )

        thread_label = threading.current_thread().name
        browser_alive = True

        def _touch_driver(action) -> None:
            nonlocal browser_alive
            if not browser_alive:
                return
            try:
                action()
            except Exception as e:
                if _session_gone(e):
                    browser_alive = False
                    logger.warning(
                        "[%s] Request %s browser disconnected mid-session (proxy %s): %s",
                        thread_label,
                        req_id,
                        _proxy_endpoint_for_log(proxy),
                        e,
                    )
                else:
                    raise

        try:
            if (
                cfg.browser_referrer_probability > 0
                and random.random() < cfg.browser_referrer_probability
            ):
                try:
                    ref = pick_browser_referrer_url(cfg.target_url)
                    driver.execute_cdp_cmd("Network.enable", {})
                    driver.execute_cdp_cmd(
                        "Network.setExtraHTTPHeaders",
                        {"headers": {"Referer": ref}},
                    )
                except Exception as e:
                    logger.debug("Referer headers: %s", e)

            self._synthetic_latency()
            start_url = (cfg.browser_start_url or "").strip() or cfg.target_url
            driver.get(start_url)
            self._synthetic_latency()

            jittered_sleep(
                *cfg.browser_initial_pause_range_sec,
                jitter_sec=cfg.browser_timing_jitter_sec,
            )

            if cfg.humanize_behavior:
                jittered_sleep(
                    *cfg.browser_reading_time_sec,
                    jitter_sec=cfg.browser_timing_jitter_sec,
                )
                _touch_driver(
                    lambda: random_browsing_behavior(driver, self._pick_behavior, cfg)
                )

            hi = min(behavior["session_duration"], cfg.browser_session_cap_sec)
            lo = cfg.browser_session_floor_sec
            if hi < lo:
                hi = lo
            session_duration = random.randint(lo, hi)
            start = time.time()

            while browser_alive and time.time() - start < session_duration:
                if self._cancel.is_set():
                    break
                if random.random() < 0.4:
                    self._synthetic_latency()
                    _touch_driver(lambda: driver.get(cfg.target_url))
                    self._synthetic_latency()
                    jittered_sleep(
                        1.0,
                        3.0,
                        jitter_sec=cfg.browser_timing_jitter_sec,
                    )
                if not browser_alive:
                    break
                if cfg.humanize_behavior:
                    _touch_driver(
                        lambda: random_browsing_behavior(
                            driver, self._pick_behavior, cfg
                        )
                    )
                if not browser_alive:
                    break
                jittered_sleep(
                    *cfg.browser_delay_range_sec,
                    jitter_sec=cfg.browser_timing_jitter_sec,
                )

            if browser_alive:
                with self._lock:
                    self._metrics["sessions_ok"] += 1
                logger.info(
                    "[%s] Request %s: OK — %s",
                    thread_label,
                    req_id,
                    datetime.now().strftime("%H:%M:%S"),
                )
            else:
                with self._lock:
                    self._metrics["sessions_fail"] += 1
                    self._metrics["navigation_errors"] += 1
        except Exception as e:
            with self._lock:
                self._metrics["sessions_fail"] += 1
                self._metrics["navigation_errors"] += 1
            msg = str(e)
            noisy = not _chrome_transient_net_error(msg)
            logger.error(
                "[%s] Request %s failed (proxy %s): %s",
                thread_label,
                req_id,
                _proxy_endpoint_for_log(proxy),
                e,
                exc_info=noisy,
            )
        finally:
            try:
                driver.quit()
            except Exception:
                pass
            if ephemeral_profile is not None:
                try:
                    shutil.rmtree(ephemeral_profile, ignore_errors=True)
                except OSError:
                    pass

    def iterations_for_worker(self, thread_index: int) -> int:
        cfg = self.config
        if cfg.total_requests_match_proxy_count:
            n = len(self._proxy_urls)
            counts = split_total_across_threads(n, cfg.threads)
            return counts[thread_index] if thread_index < len(counts) else 0
        return cfg.requests_per_thread

    def worker(self, thread_index: int = 0) -> None:
        n_iter = self.iterations_for_worker(thread_index)
        for _ in range(n_iter):
            if self._cancel.is_set():
                logger.info("Browser worker stopped (cancel requested).")
                break
            self.make_request()
