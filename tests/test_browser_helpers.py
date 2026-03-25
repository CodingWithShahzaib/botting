"""Unit tests for browser realism helpers (no browser launch)."""

from __future__ import annotations

import time

import pytest

from sendtraffic.browser.driver_factory import build_document_init_script
from sendtraffic.browser.timing import jittered_sleep
from sendtraffic.browser.url_helpers import is_internal_link, resolve_link_href


def test_resolve_link_href_relative() -> None:
    assert (
        resolve_link_href("https://example.com/a/b", "/c")
        == "https://example.com/c"
    )
    assert resolve_link_href("https://example.com/a/b", "d") == "https://example.com/a/d"


def test_is_internal_link_same_host() -> None:
    base = "https://www.example.com/page"
    assert is_internal_link("https://www.example.com/other", base, True) is True
    assert is_internal_link("https://example.com/other", base, True) is True
    assert is_internal_link("/path", base, True) is True
    assert is_internal_link("https://other.com/", base, True) is False
    assert is_internal_link("https://evil.com/", base, False) is True


def test_jittered_sleep_bounded() -> None:
    t0 = time.monotonic()
    jittered_sleep(0.01, 0.02, jitter_sec=0.01)
    assert time.monotonic() - t0 < 0.5


@pytest.mark.parametrize(
    "inject_webgl,canvas_noise,expect_sub",
    [
        (False, False, "hardwareConcurrency"),
        (True, True, "37445"),
        (False, True, "toDataURL"),
    ],
)
def test_build_document_init_script_contains_markers(
    inject_webgl: bool,
    canvas_noise: bool,
    expect_sub: str,
) -> None:
    fp = {
        "platform": "Win32",
        "hardware_concurrency": 4,
        "device_memory": 8,
        "webgl_vendor": "Intel Inc.",
        "webgl_renderer": "Intel Iris",
        "timezone": "UTC",
        "screen_resolution": "1280x720",
    }
    src = build_document_init_script(
        fp,
        inject_webgl=inject_webgl,
        canvas_noise=canvas_noise,
        navigator_languages_json='["en-US","en"]',
    )
    assert expect_sub in src
    assert "Win32" in src
    assert "en-US" in src
