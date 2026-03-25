"""Core request generator (thread-safe)."""

from __future__ import annotations

import logging
import math
import random
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup
from fake_useragent import UserAgent
from stem import Signal
from stem.control import Controller

from sendtraffic.config import Config
from sendtraffic.http_profiles import (
    build_navigation_headers,
    fingerprint_row_from_user_agent,
)
from sendtraffic.proxy import load_proxy_list_from_file
from sendtraffic.ssl_util import requests_verify
from sendtraffic.urls import target_origin
from sendtraffic.user_agents import load_or_create_user_agent_pool, persist_user_agents

logger = logging.getLogger(__name__)

_UA_FLUSH_INTERVAL_SEC = 2.0


def _clamped_lognormal_seconds(median: float, sigma: float, cap: float) -> float:
    """Positive delay with log-normal spread around ``median``; bounded by ``cap``."""
    if cap <= 0 or median <= 0:
        return 0.0
    try:
        v = math.exp(random.gauss(math.log(median), sigma))
    except ValueError:
        v = median
    return min(max(v, 0.0), cap)


@dataclass
class WorkerHttpState:
    """Per-worker counters for Sec-Fetch-Site and similar."""

    request_index: int = 0


@dataclass(frozen=True)
class RequestsClientIdentity:
    """Fixed UA + header row + behavior for one HTTP worker (optional)."""

    user_agent: str
    fingerprint_row: dict[str, Any]
    behavior: dict[str, Any]


def split_total_across_threads(total: int, thread_count: int) -> list[int]:
    """Split ``total`` items across ``thread_count`` workers as evenly as possible."""
    thread_count = max(1, thread_count)
    if total <= 0:
        return [0] * thread_count
    q, r = divmod(total, thread_count)
    return [q + (1 if i < r else 0) for i in range(thread_count)]


class TrafficGenerator:
    def __init__(self, config: Config | None = None):
        self.config = config or Config()
        self._ua = UserAgent()
        self._lock = threading.Lock()
        self._request_seq = 0
        self.proxies = load_proxy_list_from_file(self.config)
        self.user_agents = load_or_create_user_agent_pool(
            self.config.user_agents_path,
            self.config.user_agent_pool_size,
            self._ua,
        )
        self._default_headers = self._build_default_headers()
        self.behavior_profiles = self._generate_behavior_profiles()
        self._verify = requests_verify(self.config.requests_ssl_verify)
        self._cancel = threading.Event()
        self._ua_last_flush: float | None = None
        self._metrics: dict[str, Any] = {
            "transport": "requests",
            "requests_ok": 0,
            "requests_fail": 0,
        }

    def get_metrics(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._metrics)

    def _maybe_persist_user_agents(self) -> None:
        with self._lock:
            now = time.monotonic()
            if (
                self._ua_last_flush is not None
                and now - self._ua_last_flush < _UA_FLUSH_INTERVAL_SEC
            ):
                return
            self._ua_last_flush = now
            path = self.config.user_agents_path
            snapshot = list(self.user_agents)
        persist_user_agents(path, snapshot)

    def cancel(self) -> None:
        self._cancel.set()

    def reset_cancel(self) -> None:
        self._cancel.clear()

    def _build_default_headers(self) -> dict[str, str]:
        return {
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
            "Accept-Encoding": "gzip, deflate, br",
            "Connection": "keep-alive",
            "DNT": "1",
            "Upgrade-Insecure-Requests": "1",
        }

    def _next_seq(self) -> int:
        with self._lock:
            self._request_seq += 1
            return self._request_seq

    def _pick_proxy_dict(self) -> dict[str, str] | None:
        if not self.proxies:
            return None
        with self._lock:
            idx = self._request_seq % len(self.proxies)
        proxy = self.proxies[idx]
        if random.random() < 0.1:
            proxy = random.choice(self.proxies)
        return proxy

    def _pick_proxy_for_worker(self, thread_index: int) -> dict[str, str] | None:
        if not self.proxies:
            return None
        if self.config.requests_sticky_proxy_per_worker:
            idx = thread_index % len(self.proxies)
            return self.proxies[idx]
        return self._pick_proxy_dict()

    def _pick_user_agent(self) -> str:
        with self._lock:
            if not self.user_agents:
                ua = self._ua.random
                self.user_agents.append(ua)
                self._maybe_persist_user_agents()
                return ua
            idx = self._request_seq % len(self.user_agents)
            ua = self.user_agents[idx]
        if random.random() < 0.05:
            ua = self._ua.random
            with self._lock:
                self.user_agents.append(ua)
            self._maybe_persist_user_agents()
        return ua

    def _pick_user_agent_for_sticky_identity(self) -> str:
        """One random UA for the whole worker (not seq-modulo rotation)."""
        with self._lock:
            pool = list(self.user_agents)
        if pool:
            return random.choice(pool)
        ua = self._ua.random
        with self._lock:
            self.user_agents.append(ua)
        self._maybe_persist_user_agents()
        return ua

    def new_requests_client_identity(self) -> RequestsClientIdentity:
        ua = self._pick_user_agent_for_sticky_identity()
        fp = fingerprint_row_from_user_agent(ua)
        behavior = random.choice(self.behavior_profiles)
        return RequestsClientIdentity(
            user_agent=ua,
            fingerprint_row=dict(fp),
            behavior=dict(behavior),
        )

    @staticmethod
    def _generate_behavior_profiles() -> list[dict[str, Any]]:
        profiles: list[dict[str, Any]] = []
        for _ in range(50):
            profiles.append(
                {
                    "typing_speed": random.uniform(0.05, 0.3),
                    "mouse_movement": random.choice(["smooth", "jerky", "straight"]),
                    "scroll_behavior": random.choice(
                        ["smooth", "page-by-page", "none"]
                    ),
                }
            )
        return profiles

    def _sleep_uniform_or_lognormal(self, lo: float, hi: float) -> None:
        cfg = self.config
        if cfg.requests_lognormal_delays and hi > 0:
            med = max((lo + hi) / 2, 0.01)
            time.sleep(
                _clamped_lognormal_seconds(
                    med, cfg.requests_lognormal_sigma, cfg.requests_lognormal_delay_cap_sec
                )
            )
        else:
            time.sleep(random.uniform(lo, hi))

    def _simulate_delays(self, behavior: dict[str, Any]) -> None:
        if random.random() < 0.3:
            base = behavior["typing_speed"] * random.randint(1, 10)
            if self.config.requests_lognormal_delays:
                time.sleep(
                    _clamped_lognormal_seconds(
                        max(base, 0.01),
                        self.config.requests_lognormal_sigma,
                        self.config.requests_lognormal_delay_cap_sec,
                    )
                )
            else:
                time.sleep(base)
        mv = behavior["mouse_movement"]
        if mv == "smooth":
            self._sleep_uniform_or_lognormal(0.1, 0.5)
        elif mv == "jerky":
            self._sleep_uniform_or_lognormal(0.05, 0.2)
        sb = behavior["scroll_behavior"]
        if sb == "smooth":
            for _ in range(random.randint(1, 5)):
                self._sleep_uniform_or_lognormal(0.1, 0.3)
        elif sb == "page-by-page":
            self._sleep_uniform_or_lognormal(0.5, 1.5)

    def _try_renew_tor(self) -> None:
        try:
            with Controller.from_port(port=self.config.tor_control_port) as ctrl:
                ctrl.authenticate()
                ctrl.signal(Signal.NEWNYM)
        except Exception as e:
            logger.debug("Tor NEWNYM skipped: %s", e)

    def _request_headers(
        self,
        *,
        user_agent: str,
        fingerprint_row: dict[str, Any],
        sec_fetch_site: str,
        referer: str | None = None,
    ) -> dict[str, str]:
        ref = referer if referer is not None else self._pick_referer()
        return build_navigation_headers(
            self._default_headers,
            user_agent=user_agent,
            fingerprint_row=fingerprint_row,
            referer=ref,
            sec_fetch_site=sec_fetch_site,
        )

    @staticmethod
    def _retry_after_sleep_sec(response: requests.Response, attempt: int, cap: float) -> float:
        raw = (response.headers.get("Retry-After") or "").strip()
        if raw:
            try:
                sec = float(raw)
                return min(max(0.0, sec), cap)
            except ValueError:
                try:
                    dt = parsedate_to_datetime(raw)
                    if dt is not None:
                        if dt.tzinfo is None:
                            dt = dt.replace(tzinfo=timezone.utc)
                        now = datetime.now(timezone.utc)
                        return min(max(0.0, (dt - now).total_seconds()), cap)
                except (TypeError, ValueError, OSError):
                    pass
        base = min(2.0**attempt + random.uniform(0.0, 0.75), cap)
        return max(0.0, base)

    def _http_request_with_throttle(
        self,
        session: requests.Session | None,
        method: str,
        url: str,
        *,
        headers: dict[str, str],
        proxies: dict[str, str] | None,
        params: dict[str, str] | None = None,
        data: dict[str, str] | None = None,
    ) -> requests.Response:
        cfg = self.config
        timeout = cfg.request_timeout_sec
        verify = self._verify
        attempts = max(1, cfg.requests_throttle_max_retries + 1)
        cap = cfg.requests_throttle_backoff_cap_sec
        last: requests.Response | None = None
        for attempt in range(attempts):
            if self._cancel.is_set() and last is not None:
                return last
            if session is not None:
                if method == "GET":
                    last = session.get(
                        url,
                        headers=headers,
                        params=params,
                        proxies=proxies,
                        timeout=timeout,
                        verify=verify,
                    )
                elif method == "POST":
                    last = session.post(
                        url,
                        headers=headers,
                        data=data,
                        proxies=proxies,
                        timeout=timeout,
                        verify=verify,
                    )
                else:
                    last = session.head(
                        url,
                        headers=headers,
                        proxies=proxies,
                        timeout=timeout,
                        verify=verify,
                    )
            else:
                if method == "GET":
                    last = requests.get(
                        url,
                        headers=headers,
                        params=params,
                        proxies=proxies,
                        timeout=timeout,
                        verify=verify,
                    )
                elif method == "POST":
                    last = requests.post(
                        url,
                        headers=headers,
                        data=data,
                        proxies=proxies,
                        timeout=timeout,
                        verify=verify,
                    )
                else:
                    last = requests.head(
                        url,
                        headers=headers,
                        proxies=proxies,
                        timeout=timeout,
                        verify=verify,
                    )
            if last.status_code not in (429, 503):
                return last
            if attempt >= attempts - 1:
                return last
            wait = self._retry_after_sleep_sec(last, attempt, cap)
            if wait > 0:
                time.sleep(wait)
        assert last is not None
        return last

    def _pick_referer(self) -> str:
        base = target_origin(self.config.target_url)
        referers = [
            "https://www.google.com/",
            "https://www.bing.com/",
            "https://duckduckgo.com/",
            base,
        ]
        return random.choice(referers)

    @staticmethod
    def _random_query_params() -> dict[str, str]:
        if random.random() >= 0.5:
            return {}
        params: dict[str, str] = {}
        for _ in range(random.randint(1, 3)):
            k = "".join(
                random.choices("abcdefghijklmnopqrstuvwxyz", k=random.randint(3, 8))
            )
            v = "".join(
                random.choices(
                    "abcdefghijklmnopqrstuvwxyz0123456789", k=random.randint(3, 10)
                )
            )
            params[k] = v
        return params

    @staticmethod
    def _random_form_data() -> dict[str, str]:
        if random.random() >= 0.3:
            return {}
        data: dict[str, str] = {}
        for _ in range(random.randint(1, 3)):
            k = "".join(
                random.choices("abcdefghijklmnopqrstuvwxyz", k=random.randint(3, 8))
            )
            v = "".join(
                random.choices(
                    "abcdefghijklmnopqrstuvwxyz0123456789", k=random.randint(3, 10)
                )
            )
            data[k] = v
        return data

    def _filter_links(self, html: str) -> list[str]:
        try:
            soup = BeautifulSoup(html, "html.parser")
        except Exception:
            return []
        target_host = urlparse(self.config.target_url).netloc.lower()
        links: list[str] = []
        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            if not href.startswith("http"):
                continue
            if not self.config.allow_external_links:
                if urlparse(href).netloc.lower() != target_host:
                    continue
            links.append(href)
            if len(links) >= self.config.max_links_per_page:
                break
        return links

    def _follow_links(
        self,
        html: str,
        proxies: dict[str, str] | None,
        *,
        user_agent: str,
        fingerprint_row: dict[str, Any],
        document_url: str,
        behavior: dict[str, Any],
        session: requests.Session | None,
    ) -> None:
        links = self._filter_links(html)
        if not links:
            return
        link = random.choice(links)
        if random.random() >= 0.7:
            return
        self._sleep_uniform_or_lognormal(1.0, 3.0)
        self._simulate_delays(behavior)
        hdr = self._request_headers(
            user_agent=user_agent,
            fingerprint_row=fingerprint_row,
            sec_fetch_site="same-origin",
            referer=document_url,
        )
        try:
            if random.random() < 0.9:
                self._http_request_with_throttle(
                    session,
                    "GET",
                    link,
                    headers=hdr,
                    proxies=proxies,
                )
            else:
                self._http_request_with_throttle(
                    session,
                    "POST",
                    link,
                    headers=hdr,
                    proxies=proxies,
                    data=self._random_form_data(),
                )
            if random.random() < 0.4:
                self._sleep_uniform_or_lognormal(1.0, 2.0)
                self._simulate_delays(behavior)
                back = self._request_headers(
                    user_agent=user_agent,
                    fingerprint_row=fingerprint_row,
                    sec_fetch_site="same-origin",
                    referer=link,
                )
                self._http_request_with_throttle(
                    session,
                    "GET",
                    self.config.target_url,
                    headers=back,
                    proxies=proxies,
                )
        except requests.RequestException as e:
            logger.debug("follow_links: %s", e)

    def make_request(
        self,
        session: requests.Session | None = None,
        *,
        thread_index: int = 0,
        worker_state: WorkerHttpState | None = None,
        identity: RequestsClientIdentity | None = None,
    ) -> tuple[int | None, int]:
        seq = self._next_seq()
        cfg = self.config

        if identity is not None:
            ua = identity.user_agent
            fp_row = identity.fingerprint_row
            behavior = identity.behavior
        else:
            ua = self._pick_user_agent()
            fp_row = fingerprint_row_from_user_agent(ua)
            behavior = random.choice(self.behavior_profiles)

        lo, hi = cfg.pre_request_delay_sec
        if cfg.requests_lognormal_delays and hi > 0:
            med = max((lo + hi) / 2, 0.01)
            time.sleep(
                _clamped_lognormal_seconds(
                    med, cfg.requests_lognormal_sigma, cfg.requests_lognormal_delay_cap_sec
                )
            )
        else:
            time.sleep(random.uniform(lo, hi))

        use_tor = random.random() < cfg.tor_probability
        proxies: dict[str, str] | None
        if use_tor:
            proxies = dict(cfg.tor_proxies)
            if random.random() < cfg.tor_renew_probability:
                self._try_renew_tor()
        elif random.random() < cfg.use_file_proxy_probability:
            proxies = self._pick_proxy_for_worker(thread_index)
        else:
            proxies = None

        if worker_state is not None:
            sec_fetch = "none" if worker_state.request_index == 0 else "same-origin"
            worker_state.request_index += 1
        else:
            sec_fetch = random.choice(["same-origin", "cross-site", "none"])

        headers = self._request_headers(
            user_agent=ua,
            fingerprint_row=fp_row,
            sec_fetch_site=sec_fetch,
        )
        self._simulate_delays(behavior)
        url = cfg.target_url

        try:
            if random.random() < 0.9:
                method = random.choice(["GET", "HEAD"])
            else:
                method = "POST"

            if method == "GET":
                r = self._http_request_with_throttle(
                    session,
                    "GET",
                    url,
                    headers=headers,
                    proxies=proxies,
                    params=self._random_query_params(),
                )
            elif method == "POST":
                r = self._http_request_with_throttle(
                    session,
                    "POST",
                    url,
                    headers=headers,
                    proxies=proxies,
                    data=self._random_form_data(),
                )
            else:
                r = self._http_request_with_throttle(
                    session,
                    "HEAD",
                    url,
                    headers=headers,
                    proxies=proxies,
                )

            self._simulate_delays(behavior)

            if (
                random.random() < cfg.follow_links_probability
                and r.status_code == 200
                and "text/html" in r.headers.get("Content-Type", "")
            ):
                self._follow_links(
                    r.text,
                    proxies,
                    user_agent=ua,
                    fingerprint_row=fp_row,
                    document_url=url,
                    behavior=behavior,
                    session=session,
                )

            lo_d, hi_d = cfg.delay_range_sec
            if cfg.requests_lognormal_delays and hi_d > 0:
                med_d = max((lo_d + hi_d) / 2, 0.01)
                time.sleep(
                    _clamped_lognormal_seconds(
                        med_d,
                        cfg.requests_lognormal_sigma,
                        cfg.requests_lognormal_delay_cap_sec,
                    )
                )
            else:
                time.sleep(random.uniform(lo_d, hi_d))
            return r.status_code, seq

        except requests.RequestException as e:
            logger.warning("Request failed: %s", e)
            return None, seq

    def iterations_for_worker(self, thread_index: int) -> int:
        cfg = self.config
        if cfg.total_requests_match_proxy_count:
            n = len(self.proxies)
            counts = split_total_across_threads(n, cfg.threads)
            return counts[thread_index] if thread_index < len(counts) else 0
        return cfg.requests_per_thread

    def worker(self, thread_index: int = 0) -> None:
        n_iter = self.iterations_for_worker(thread_index)
        sess: requests.Session | None = None
        if self.config.requests_use_worker_session:
            sess = requests.Session()
        state = WorkerHttpState()
        ident: RequestsClientIdentity | None = None
        if self.config.requests_sticky_client_identity:
            ident = self.new_requests_client_identity()
        try:
            for _ in range(n_iter):
                if self._cancel.is_set():
                    logger.info("Worker stopped (cancel requested).")
                    break
                status, seq = self.make_request(
                    sess,
                    thread_index=thread_index,
                    worker_state=state,
                    identity=ident,
                )
                with self._lock:
                    if status is not None:
                        self._metrics["requests_ok"] += 1
                    else:
                        self._metrics["requests_fail"] += 1
                if status is not None:
                    logger.info(
                        "Request %s: %s — %s",
                        seq,
                        status,
                        datetime.now().strftime("%H:%M:%S"),
                    )
        finally:
            if sess is not None:
                sess.close()
