"""Undetected Chrome setup (options, proxy, CDP stealth hooks)."""

from __future__ import annotations

import json
import logging
import threading
from pathlib import Path
from typing import Any

import undetected_chromedriver as uc
from webdriver_manager.chrome import ChromeDriverManager

from sendtraffic.browser.fingerprints import navigator_languages_json_array
from sendtraffic.config import Config

logger = logging.getLogger(__name__)

# webdriver-manager logs "====== WebDriver manager ======" on every install() check; keep warnings only.
logging.getLogger("WDM").setLevel(logging.WARNING)

# undetected_chromedriver patches chromedriver on disk; concurrent threads must not race patch_exe.
_uc_startup_lock = threading.Lock()

# ChromeDriverManager().install() logs and hits disk every call; cache path for all sessions.
_managed_chromedriver_lock = threading.Lock()
_managed_chromedriver_path: str | None = None


def _get_managed_chromedriver_path() -> str | None:
    """Resolve chromedriver via webdriver-manager once per process (avoids per-session WDM spam)."""
    global _managed_chromedriver_path
    with _managed_chromedriver_lock:
        if _managed_chromedriver_path is not None:
            return _managed_chromedriver_path
        try:
            _managed_chromedriver_path = ChromeDriverManager().install()
        except Exception as e:
            logger.warning("ChromeDriverManager failed (%s); falling back to PATH", e)
            return None
        return _managed_chromedriver_path

def build_stealth_base(navigator_languages_json: str) -> str:
    """navigator_languages_json: JSON array literal, e.g. '[\"en-US\",\"en\"]' for injection."""
    return f"""
Object.defineProperty(navigator, 'webdriver', {{
  get: () => undefined
}});
Object.defineProperty(navigator, 'plugins', {{
  get: () => [1, 2, 3, 4, 5]
}});
Object.defineProperty(navigator, 'languages', {{
  get: () => {navigator_languages_json}
}});
"""


def build_document_init_script(
    fingerprint: dict[str, Any],
    *,
    inject_webgl: bool,
    canvas_noise: bool,
    navigator_languages_json: str,
) -> str:
    """
    Script evaluated on every new document: aligns navigator with fingerprint fields.
    WebGL shims run only when ``inject_webgl`` is True (requires GPU not disabled).
    """
    platform = json.dumps(str(fingerprint.get("platform", "Win32")))
    hc = int(fingerprint.get("hardware_concurrency", 8))
    dm = int(fingerprint.get("device_memory", 8))
    parts: list[str] = [build_stealth_base(navigator_languages_json)]
    parts.append(
        f"Object.defineProperty(navigator, 'platform', {{ get: () => {platform} }});"
    )
    parts.append(
        "Object.defineProperty(navigator, 'hardwareConcurrency', "
        f"{{ get: () => {hc} }});"
    )
    parts.append(
        "try { Object.defineProperty(navigator, 'deviceMemory', "
        f"{{ get: () => {dm} }}); "
        + "} catch (e) {}"
    )
    if inject_webgl:
        vendor = json.dumps(str(fingerprint.get("webgl_vendor", "Intel Inc.")))
        renderer = json.dumps(str(fingerprint.get("webgl_renderer", "ANGLE")))
        parts.append(
            f"""
(function() {{
  const vendor = {vendor};
  const renderer = {renderer};
  const VENDOR_ENUM = 37445;
  const RENDERER_ENUM = 37446;
  function wrap(proto) {{
    if (!proto || !proto.getParameter) return;
    const orig = proto.getParameter;
    proto.getParameter = function(p) {{
      if (p === VENDOR_ENUM) return vendor;
      if (p === RENDERER_ENUM) return renderer;
      return orig.apply(this, arguments);
    }};
  }}
  wrap(WebGLRenderingContext.prototype);
  if (typeof WebGL2RenderingContext !== 'undefined') {{
    wrap(WebGL2RenderingContext.prototype);
  }}
}})();
"""
        )
    if canvas_noise:
        parts.append(
            """
(function() {
  const orig = HTMLCanvasElement.prototype.toDataURL;
  HTMLCanvasElement.prototype.toDataURL = function(...args) {
    try {
      const ctx = this.getContext('2d');
      if (ctx && this.width > 0 && this.height > 0) {
        ctx.fillStyle = 'rgba(255,255,255,0.0001)';
        ctx.fillRect(0, 0, 1, 1);
      }
    } catch (e) {}
    return orig.apply(this, args);
  };
})();
"""
        )
    return "\n".join(parts)


def create_undetected_chrome(
    config: Config,
    user_agent: str,
    fingerprint: dict[str, Any],
    proxy_url: str | None,
    *,
    user_data_dir_override: str | None = None,
) -> Any:
    options = uc.ChromeOptions()

    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_argument("--disable-infobars")
    options.add_argument("--disable-extensions")
    options.add_argument("--disable-notifications")
    options.add_argument("--disable-save-password-bubble")
    options.add_argument("--disable-sync")
    if config.browser_disable_web_security:
        options.add_argument("--disable-web-security")
        options.add_argument("--allow-running-insecure-content")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")

    options.add_argument(f"--user-agent={user_agent}")
    options.add_argument(f"--window-size={fingerprint['screen_resolution']}")
    locale_lang = str(fingerprint.get("locale_lang") or "en-US").strip() or "en-US"
    options.add_argument(f"--lang={locale_lang}")

    if proxy_url:
        if proxy_url.startswith("http"):
            options.add_argument(f"--proxy-server={proxy_url}")
        elif proxy_url.startswith("socks"):
            host_part = proxy_url.split("://", 1)[-1]
            options.add_argument(f"--proxy-server=socks5://{host_part}")

    ud = user_data_dir_override if user_data_dir_override is not None else config.browser_user_data_dir
    if ud and str(ud).strip():
        p = Path(str(ud).strip()).expanduser()
        p.mkdir(parents=True, exist_ok=True)
        options.add_argument(f"--user-data-dir={p.resolve()}")

    if config.block_trackers:
        options.add_argument("--disable-3d-apis")
        options.add_argument("--disable-accelerated-2d-canvas")
        options.add_argument("--disable-accelerated-jpeg-decoding")
        options.add_argument("--disable-accelerated-mjpeg-decode")
        options.add_argument("--disable-accelerated-video-decode")
        options.add_argument("--disable-gpu")
        options.add_argument("--disable-software-rasterizer")

    if config.headless:
        options.add_argument("--headless=new")

    driver_path = config.chrome_driver_executable_path
    if driver_path:
        dp = Path(driver_path).expanduser()
        if not dp.is_file():
            raise FileNotFoundError(
                f"ChromeDriver not found or not a file: {driver_path!r} "
                "(use Browse on the Browser tab, or leave empty for webdriver-manager)."
            )
        driver_path = str(dp.resolve())
    else:
        driver_path = _get_managed_chromedriver_path()

    browser_path = config.chrome_browser_executable_path
    if browser_path:
        bp = Path(browser_path).expanduser()
        if not bp.is_file():
            raise FileNotFoundError(
                f"Chrome/Chromium executable not found: {browser_path!r}. "
                "Set “Chrome browser path” to chrome.exe (not chromedriver.exe), "
                "or install Google Chrome in the default location."
            )
        browser_path = str(bp.resolve())

    kwargs: dict[str, Any] = {"options": options}
    if config.chrome_version_main is not None:
        kwargs["version_main"] = config.chrome_version_main
    if driver_path:
        kwargs["driver_executable_path"] = driver_path
    if browser_path:
        kwargs["browser_executable_path"] = browser_path

    logger.info(
        "Starting undetected Chrome (driver=%s, browser=%s)",
        driver_path or "(auto)",
        browser_path or "(auto-detect)",
    )

    with _uc_startup_lock:
        driver = uc.Chrome(**kwargs)

    inject_webgl = not config.block_trackers
    if config.block_trackers and fingerprint.get("webgl_vendor"):
        logger.debug(
            "block_trackers=True: skipping WebGL fingerprint injection "
            "(GPU disabled; enable humanize + disable block_trackers to test WebGL overrides)."
        )

    langs_json = navigator_languages_json_array(fingerprint)
    doc_script = build_document_init_script(
        fingerprint,
        inject_webgl=inject_webgl,
        canvas_noise=config.browser_canvas_noise,
        navigator_languages_json=langs_json,
    )
    driver.execute_cdp_cmd(
        "Page.addScriptToEvaluateOnNewDocument",
        {"source": doc_script},
    )

    tz = str(fingerprint.get("timezone") or "").strip()
    if tz:
        try:
            driver.execute_cdp_cmd(
                "Emulation.setTimezoneOverride",
                {"timezoneId": tz},
            )
        except Exception as e:
            logger.debug("Timezone override skipped: %s", e)

    return driver
