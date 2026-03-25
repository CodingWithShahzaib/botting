"""
HTTP load / crawl-style client for authorized testing only.
Use only against systems you own or have explicit permission to test.

Run GUI: ``python -m sendtraffic`` (or ``python -m sendtraffic.gui``).
Headless CLI: ``python -m sendtraffic.runner``.
"""

from sendtraffic.config import Config
from sendtraffic.generator import TrafficGenerator
from sendtraffic.proxy import (
    check_proxy_works,
    load_browser_proxy_urls,
    load_proxy_list_from_file,
    normalize_proxy_for_requests,
)
from sendtraffic.runner import main, run_load_test
from sendtraffic.urls import target_origin
from sendtraffic.user_agents import load_or_create_user_agent_pool, persist_user_agents

__all__ = [
    "BrowserTrafficGenerator",
    "Config",
    "TrafficGenerator",
    "check_proxy_works",
    "load_browser_proxy_urls",
    "load_or_create_user_agent_pool",
    "load_proxy_list_from_file",
    "main",
    "normalize_proxy_for_requests",
    "persist_user_agents",
    "run_load_test",
    "target_origin",
]


def __getattr__(name: str):
    if name == "BrowserTrafficGenerator":
        from sendtraffic.browser.generator import BrowserTrafficGenerator

        return BrowserTrafficGenerator
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
