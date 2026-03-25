"""Align HTTP navigation headers with User-Agent (Client Hints only for Chromium)."""

from __future__ import annotations

import random
import re
from typing import Any


def _navigator_languages_for_locale(locale_lang: str) -> list[str]:
    """Primary tag + fallbacks for navigator.languages (browser injection)."""
    lang = (locale_lang or "en-US").strip() or "en-US"
    primary = lang.split("-")[0].lower()
    if primary == "en":
        if lang.lower().startswith("en-gb"):
            return ["en-GB", "en"]
        return ["en-US", "en"]
    if primary == "ja":
        return ["ja-JP", "ja", "en-US", "en"]
    if primary == "de":
        return ["de-DE", "de", "en-US", "en"]
    if primary == "fr":
        return ["fr-FR", "fr", "en-US", "en"]
    return [lang, primary, "en-US", "en"]


def fingerprint_row_from_user_agent(ua: str) -> dict[str, Any]:
    """
    Derive HTTP ``Accept-Language`` / navigator platform row from a User-Agent string
    so headers match the UA (authorized testing / reduced inconsistency).
    """
    if not ua or not str(ua).strip():
        return {
            "platform": "Win32",
            "accept_language": "en-US,en;q=0.9",
            "locale_lang": "en-US",
            "navigator_languages": ["en-US", "en"],
        }
    u = ua
    low = u.lower()

    # Locale hints (optional substrings in real UAs).
    accept_language = "en-US,en;q=0.9"
    if "en-gb" in low or "uk)" in low or "united kingdom" in low:
        accept_language = "en-GB,en;q=0.8"
    elif "de-de" in low or "; de)" in low:
        accept_language = "de-DE,de;q=0.9,en;q=0.5"
    elif "fr-fr" in low or "; fr)" in low:
        accept_language = "fr-FR,fr;q=0.9,en;q=0.5"
    elif "ja-jp" in low or "japanese" in low:
        accept_language = "ja-JP,ja;q=0.9,en-US;q=0.5,en;q=0.4"

    # Platform (navigator.platform-style; must match OS story in UA).
    platform = "Win32"
    if "iphone" in low:
        platform = "iPhone"
    elif "ipad" in low:
        platform = "MacIntel"
    elif "android" in low:
        platform = "Linux armv8l"
    elif "mac os x" in low or "macintosh" in low:
        platform = "MacIntel"
    elif "linux" in low or "x11" in low:
        if "arm" in low or "aarch64" in low:
            platform = "Linux armv8l"
        else:
            platform = "Linux x86_64"
    elif "windows phone" in low:
        platform = "Win32"
    elif "windows nt" in low or "win64" in low or "win32" in low:
        platform = "Win32"

    first = accept_language.split(",")[0].split(";")[0].strip()
    locale_lang = first or "en-US"
    nav_langs = _navigator_languages_for_locale(locale_lang)

    return {
        "platform": platform,
        "accept_language": accept_language,
        "locale_lang": locale_lang,
        "navigator_languages": nav_langs,
    }


_WEBGL_BY_NAV_PLATFORM: dict[str, tuple[str, str]] = {
    "Win32": (
        "Intel Inc.",
        "ANGLE (Intel(R) UHD Graphics 620 Direct3D11 vs_5_0 ps_5_0)",
    ),
    "MacIntel": ("Apple Inc.", "Apple GPU"),
    "Linux x86_64": (
        "Intel",
        "Mesa Intel(R) UHD Graphics 620 (KBL GT2)",
    ),
    "Linux armv8l": ("Qualcomm", "Adreno (TM) 640"),
    "iPhone": ("Apple Inc.", "Apple GPU"),
}


def align_browser_fingerprint_to_user_agent(
    fingerprint: dict[str, Any], user_agent: str
) -> None:
    """Mutate ``fingerprint`` so platform, locale, and WebGL strings match ``user_agent``."""
    row = fingerprint_row_from_user_agent(user_agent)
    fingerprint["platform"] = row["platform"]
    fingerprint["locale_lang"] = row["locale_lang"]
    fingerprint["navigator_languages"] = list(row["navigator_languages"])
    pl = str(row["platform"])
    wg = _WEBGL_BY_NAV_PLATFORM.get(pl)
    if wg is not None:
        fingerprint["webgl_vendor"], fingerprint["webgl_renderer"] = wg


def chromium_major_from_ua(ua: str) -> int | None:
    """Return major version if UA looks like Chromium-family; else None (omit Client Hints)."""
    if not ua:
        return None
    if "Firefox/" in ua or "FxiOS/" in ua:
        return None
    if (
        "Safari/" in ua
        and "Chrome/" not in ua
        and "CriOS/" not in ua
        and "Edg" not in ua
        and "OPR/" not in ua
        and "Chromium/" not in ua
    ):
        return None
    for pattern in (
        r"(?:Chrome|CriOS)/(\d+)",
        r"Edg(?:e|iOS)?/(\d+)",
        r"Chromium/(\d+)",
        r"OPR/(\d+)",
    ):
        m = re.search(pattern, ua)
        if m:
            return int(m.group(1))
    return None


def ua_looks_mobile(ua: str) -> bool:
    u = ua.lower()
    if "iphone" in u or "ipad" in u or "ipod" in u:
        return True
    if "android" in u and "chrome" in u:
        return True
    if "mobile" in u and "safari" in u and "chrome" not in u:
        return True
    return "mobile" in u


def navigator_platform_to_sec_ch_ua_platform(nav_platform: str) -> str:
    if nav_platform == "Win32":
        return "Windows"
    if nav_platform == "MacIntel":
        return "macOS"
    if "Linux" in nav_platform:
        return "Linux"
    return "Windows"


def sec_ch_ua_platform_for_ua(ua: str, navigator_platform: str) -> str:
    if ua_looks_mobile(ua):
        if any(x in ua for x in ("iPhone", "iPad", "iOS", "FxiOS")):
            return "iOS"
        return "Android"
    return navigator_platform_to_sec_ch_ua_platform(navigator_platform)


def build_sec_ch_ua(major: int) -> str:
    v = str(major)
    return (
        f'"Chromium";v="{v}", "Google Chrome";v="{v}", "Not_A Brand";v="99"'
    )


def build_navigation_headers(
    base_headers: dict[str, str],
    *,
    user_agent: str,
    fingerprint_row: dict[str, Any],
    referer: str,
    sec_fetch_site: str,
) -> dict[str, str]:
    """Merge base headers with a coherent UA + optional Client Hints + Accept-Language."""
    h = dict(base_headers)
    h["User-Agent"] = user_agent
    h["Referer"] = referer
    h["Accept-Language"] = str(
        fingerprint_row.get("accept_language", "en-US,en;q=0.9")
    )
    h["Cache-Control"] = random.choice(["max-age=0", "no-cache"])
    h["Sec-Fetch-Dest"] = "document"
    h["Sec-Fetch-Mode"] = "navigate"
    h["Sec-Fetch-Site"] = sec_fetch_site
    h["Sec-Fetch-User"] = "?1"

    major = chromium_major_from_ua(user_agent)
    if major is not None:
        nav_plat = str(fingerprint_row.get("platform", "Win32"))
        h["Sec-CH-UA"] = build_sec_ch_ua(major)
        h["Sec-CH-UA-Mobile"] = "?1" if ua_looks_mobile(user_agent) else "?0"
        ch_plat = sec_ch_ua_platform_for_ua(user_agent, nav_plat)
        h["Sec-CH-UA-Platform"] = f'"{ch_plat}"'
    else:
        for key in ("Sec-CH-UA", "Sec-CH-UA-Mobile", "Sec-CH-UA-Platform"):
            h.pop(key, None)

    return h
