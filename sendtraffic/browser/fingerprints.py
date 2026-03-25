"""Rich fingerprint payloads for browser window / CDP (from 2ndgen-style bot)."""

from __future__ import annotations

import json
import random
from typing import Any

# Timezone + Chrome --lang + navigator.languages (consistent locale signals).
_LOCALE_BY_TIMEZONE: dict[str, dict[str, Any]] = {
    "UTC": {
        "locale_lang": "en-US",
        "navigator_languages": ["en-US", "en"],
    },
    "America/New_York": {
        "locale_lang": "en-US",
        "navigator_languages": ["en-US", "en"],
    },
    "Europe/London": {
        "locale_lang": "en-GB",
        "navigator_languages": ["en-GB", "en"],
    },
    "Asia/Tokyo": {
        "locale_lang": "ja-JP",
        "navigator_languages": ["ja-JP", "ja", "en-US", "en"],
    },
}

# Correlated GPU / screen / OS (avoid random cross-product mismatches).
_DEVICE_ARCHETYPES: tuple[dict[str, Any], ...] = (
    {
        "platform": "Win32",
        "webgl_vendor": "Intel Inc.",
        "webgl_renderer": (
            "ANGLE (Intel(R) UHD Graphics 620 Direct3D11 vs_5_0 ps_5_0)"
        ),
        "screen_w": (1280, 1920),
        "screen_h": (720, 1080),
        "hardware_concurrency_choices": (4, 8, 12),
        "device_memory_choices": (4, 8, 16),
    },
    {
        "platform": "Win32",
        "webgl_vendor": "NVIDIA Corporation",
        "webgl_renderer": (
            "ANGLE (NVIDIA GeForce GTX 1660 Ti Direct3D11 vs_5_0 ps_5_0)"
        ),
        "screen_w": (1366, 2560),
        "screen_h": (768, 1440),
        "hardware_concurrency_choices": (8, 12, 16),
        "device_memory_choices": (8, 16, 32),
    },
    {
        "platform": "MacIntel",
        "webgl_vendor": "Apple Inc.",
        "webgl_renderer": "Apple GPU",
        "screen_w": (1440, 1920),
        "screen_h": (900, 1200),
        "hardware_concurrency_choices": (8, 10, 12),
        "device_memory_choices": (8, 16),
    },
    {
        "platform": "Linux x86_64",
        "webgl_vendor": "Intel",
        "webgl_renderer": "Mesa Intel(R) UHD Graphics 620 (KBL GT2)",
        "screen_w": (1280, 1920),
        "screen_h": (800, 1080),
        "hardware_concurrency_choices": (4, 8, 12),
        "device_memory_choices": (4, 8, 16),
    },
)

_FONTS_POOL = (
    "Arial, Helvetica, sans-serif, Times New Roman, Courier New",
    "Arial, sans-serif, Verdana, Tahoma, Times New Roman",
    "Helvetica, Arial, sans-serif, Georgia, Times New Roman",
)
_PLUGINS_POOL = (
    "PDF Viewer, Chrome PDF Viewer, Native Client",
    "Chrome PDF Viewer, Widevine Content Decryption Module",
    "Chrome PDF Viewer, Widevine Content Decryption Module, PDF Viewer",
)


def generate_browser_fingerprints(count: int = 100) -> list[dict[str, Any]]:
    fps: list[dict[str, Any]] = []
    for _ in range(count):
        arch = random.choice(_DEVICE_ARCHETYPES)
        timezone = random.choice(list(_LOCALE_BY_TIMEZONE.keys()))
        loc = _LOCALE_BY_TIMEZONE[timezone]
        langs = loc["navigator_languages"]
        w0, w1 = arch["screen_w"]
        h0, h1 = arch["screen_h"]
        fps.append(
            {
                "platform": arch["platform"],
                "hardware_concurrency": random.choice(
                    arch["hardware_concurrency_choices"]
                ),
                "device_memory": random.choice(arch["device_memory_choices"]),
                "screen_resolution": (
                    f"{random.randint(w0, w1)}x{random.randint(h0, h1)}"
                ),
                "color_depth": random.choice([24, 32]),
                "timezone": timezone,
                "locale_lang": loc["locale_lang"],
                "navigator_languages": list(langs),
                "webgl_vendor": arch["webgl_vendor"],
                "webgl_renderer": arch["webgl_renderer"],
                "plugins": random.choice(_PLUGINS_POOL),
                "fonts": random.choice(_FONTS_POOL),
            }
        )
    return fps


def navigator_languages_json_array(fingerprint: dict[str, Any]) -> str:
    langs = fingerprint.get("navigator_languages")
    if not isinstance(langs, list) or not langs:
        langs = ["en-US", "en"]
    return json.dumps([str(x) for x in langs])
