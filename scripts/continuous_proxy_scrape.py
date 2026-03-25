#!/usr/bin/env python3
"""
Continuously scrape several sources (free-proxy-list.net, hide.mn, plus public lists:
GitHub shiftytr + TheSpeedX HTTP list, ProxyScrape HTTP/HTTPS, Geonode, optional proxyscan.io),
merge new lines into the proxy file, then re-validate **every** line in that file and
rewrite it keeping only working **HTTP/HTTPS** proxies. SOCKS lines are not scraped and are
dropped on validate. The merge step never drops existing unique lines by scrape source;
validation removes lines that fail the check or use non-HTTP schemes.

On startup, if stdin is a terminal, you are prompted (y/n) for each source unless
``--no-menu`` is set. Use ``--skip-*`` / ``--no-extra-sources`` to change the defaults
used for the prompt or for non-interactive runs.

Stop with Ctrl+C.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import requests

from sendtraffic.extra_proxy_list_sources import (
    DEFAULT_PROXYSCAN_URL,
    ScrapeSessionParams,
    run_extra_public_proxy_fetches,
)
from sendtraffic.proxy_scrape_jobs import (
    FreeProxyListJobParams,
    HideMnJobParams,
    ValidateProxyFileJobParams,
    run_free_proxy_list_job,
    run_hide_mn_job,
    run_validate_proxy_file_job,
)

logger = logging.getLogger(__name__)

DEFAULT_FREE_URL = "https://free-proxy-list.net/en/"
DEFAULT_HIDE_URL = "https://hide.mn/en/proxy-list/"


@dataclass(frozen=True)
class ScrapeSourceSelection:
    """Per-cycle scrape toggles (chosen once at startup unless --no-menu)."""

    use_free: bool = True
    use_hide: bool = True
    use_shiftytr: bool = True
    use_speedx: bool = True
    use_proxyscrape: bool = True
    use_geonode: bool = True
    use_proxyscan: bool = True


def _parse_yes_no(line: str, *, default: bool) -> bool:
    s = line.strip().lower()
    if not s:
        return default
    if s in ("y", "yes", "1", "true", "on"):
        return True
    if s in ("n", "no", "0", "false", "off"):
        return False
    return default


def _prompt_yes_no(label: str, default: bool) -> bool:
    hint = "Y/n" if default else "y/N"
    try:
        raw = input(f"  {label} [{hint}]: ")
    except EOFError:
        return default
    return _parse_yes_no(raw, default=default)


def prompt_scrape_sources(defaults: ScrapeSourceSelection) -> ScrapeSourceSelection:
    print(
        "\nWhich sources should each cycle use? (Enter = default shown in brackets)\n"
        "  HTML scrapers:",
        flush=True,
    )
    use_free = _prompt_yes_no("1. free-proxy-list.net", defaults.use_free)
    use_hide = _prompt_yes_no("2. hide.mn", defaults.use_hide)
    print("  Public lists / APIs:", flush=True)
    use_shiftytr = _prompt_yes_no("3. GitHub shiftytr/proxy-list", defaults.use_shiftytr)
    use_speedx = _prompt_yes_no("4. GitHub TheSpeedX (http.txt only)", defaults.use_speedx)
    use_proxyscrape = _prompt_yes_no(
        "5. ProxyScrape (getproxies http + https only)", defaults.use_proxyscrape
    )
    use_geonode = _prompt_yes_no("6. Geonode API (paginated)", defaults.use_geonode)
    use_proxyscan = _prompt_yes_no("7. proxyscan.io JSON", defaults.use_proxyscan)
    return ScrapeSourceSelection(
        use_free=use_free,
        use_hide=use_hide,
        use_shiftytr=use_shiftytr,
        use_speedx=use_speedx,
        use_proxyscrape=use_proxyscrape,
        use_geonode=use_geonode,
        use_proxyscan=use_proxyscan,
    )


def _selection_summary(sel: ScrapeSourceSelection) -> str:
    on = [
        name
        for name, ok in (
            ("free-proxy-list", sel.use_free),
            ("hide.mn", sel.use_hide),
            ("shiftytr", sel.use_shiftytr),
            ("TheSpeedX", sel.use_speedx),
            ("ProxyScrape", sel.use_proxyscrape),
            ("Geonode", sel.use_geonode),
            ("proxyscan", sel.use_proxyscan),
        )
        if ok
    ]
    return ", ".join(on) if on else "(none — validation-only)"


def default_selection_from_args(args: argparse.Namespace) -> ScrapeSourceSelection:
    no_extras = args.no_extra_sources
    return ScrapeSourceSelection(
        use_free=not args.skip_free,
        use_hide=not args.skip_hide,
        use_shiftytr=not no_extras and not args.skip_shiftytr,
        use_speedx=not no_extras and not args.skip_speedx,
        use_proxyscrape=not no_extras and not args.skip_proxyscrape,
        use_geonode=not no_extras and not args.skip_geonode,
        use_proxyscan=not no_extras
        and not args.skip_proxyscan
        and args.proxyscan_url.strip() not in ("-", "none", "off"),
    )


def _default_validate_workers() -> int:
    n = os.cpu_count() or 8
    return min(32, max(4, n))


def _proxy_line_count(path: Path) -> int:
    if not path.is_file():
        return 0
    n = 0
    for raw in path.read_text(encoding="utf-8").splitlines():
        s = raw.strip()
        if s and not s.startswith("#"):
            n += 1
    return n


def validate_and_rewrite_file(
    path: Path,
    params: ValidateProxyFileJobParams,
    *,
    log: logging.Logger,
) -> None:
    if not path.is_file():
        log.info("Skip full-file validation: %s not found", path)
        return
    if _proxy_line_count(path) == 0:
        log.info("Skip full-file validation: no proxy lines in %s", path)
        return

    _resolved, valid, invalid, skipped = run_validate_proxy_file_job(
        params, log=log, cancel_event=None
    )
    path.write_text("\n".join(valid) + ("\n" if valid else ""), encoding="utf-8")
    log.info(
        "Rewrote %s: %d OK, %d removed (failed/unparseable), %s blank/comments ignored",
        path,
        len(valid),
        len(invalid),
        skipped,
    )


def run_cycle(
    *,
    sources: ScrapeSourceSelection,
    free_params: FreeProxyListJobParams,
    hide_params: HideMnJobParams,
    validate_params: ValidateProxyFileJobParams,
    extra_session: ScrapeSessionParams,
    extra_fetch_options: dict,
    log: logging.Logger,
) -> None:
    if sources.use_free:
        log.info("=== Cycle: scrape free-proxy-list.net ===")
        run_free_proxy_list_job(free_params, log=log)
    else:
        log.info("=== Cycle: skip free-proxy-list.net (disabled) ===")

    if sources.use_hide:
        log.info("=== Cycle: scrape hide.mn ===")
        try:
            run_hide_mn_job(hide_params, log=log)
        except RuntimeError as e:
            log.warning("hide.mn: %s", e)
    else:
        log.info("=== Cycle: skip hide.mn (disabled) ===")

    extras_on = (
        sources.use_shiftytr
        or sources.use_speedx
        or sources.use_proxyscrape
        or sources.use_geonode
        or sources.use_proxyscan
    )
    if extras_on:
        log.info("=== Cycle: merge public proxy lists (GitHub, ProxyScrape, Geonode, …) ===")
        fetch_kw = {
            k: v
            for k, v in extra_fetch_options.items()
            if k not in ("geonode_pages",)
        }
        fetch_kw["geonode_max_pages"] = extra_fetch_options.get("geonode_pages", 10)
        fetch_kw["skip_shiftytr"] = not sources.use_shiftytr
        fetch_kw["skip_speedx"] = not sources.use_speedx
        fetch_kw["skip_proxyscrape"] = not sources.use_proxyscrape
        fetch_kw["skip_geonode"] = not sources.use_geonode
        fetch_kw["skip_proxyscan"] = not sources.use_proxyscan
        run_extra_public_proxy_fetches(
            validate_params.file_path,
            extra_session,
            log=log,
            **fetch_kw,
        )
    elif not extras_on:
        log.info("=== Cycle: skip all extra public lists (none enabled) ===")

    out = Path(validate_params.file_path)
    log.info("=== Cycle: validate entire file %s ===", out)
    validate_and_rewrite_file(out, validate_params, log=log)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "-o",
        "--output",
        default="proxies.txt",
        help="Proxy list path (default: proxies.txt). Always merged on scrape; rewritten after validate.",
    )
    parser.add_argument(
        "--sleep",
        type=float,
        default=120.0,
        metavar="SEC",
        help="Seconds to wait after each full cycle before starting the next (default: 120).",
    )
    parser.add_argument("--free-url", default=DEFAULT_FREE_URL)
    parser.add_argument("--hide-url", default=DEFAULT_HIDE_URL)
    parser.add_argument("--https-only", action="store_true")
    parser.add_argument("--elite-only", action="store_true")
    parser.add_argument("--country-free", default="", metavar="CC")
    parser.add_argument("--max-pages", type=int, default=1, metavar="N")
    parser.add_argument("--page-step", type=int, default=64, metavar="N")
    parser.add_argument("--anonymity", default="")
    parser.add_argument("--speed-max-ms", type=int, default=0, metavar="MS")
    parser.add_argument("--country-hide", default="")
    parser.add_argument("--user-agents", default="user_agents.json")
    parser.add_argument("--proxy-file", default="", help="Optional outbound proxy for fetches")
    parser.add_argument("--no-ssl-verify", action="store_true")
    parser.add_argument("--full-browser-headers", action="store_true")
    parser.add_argument("--check-url", default="")
    parser.add_argument("--check-timeout", type=float, default=0.0, metavar="SEC")
    parser.add_argument(
        "--check-connect-timeout",
        type=float,
        default=0.0,
        metavar="SEC",
        help="TCP/proxy connect cap (0 = auto from read timeout or Config).",
    )
    parser.add_argument(
        "--validate-workers",
        type=int,
        default=_default_validate_workers(),
        metavar="N",
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    parser.add_argument(
        "--no-extra-sources",
        action="store_true",
        help="Default all extra public sources to off (menu defaults / --no-menu behavior).",
    )
    parser.add_argument(
        "--no-menu",
        action="store_true",
        help="Do not prompt for sources (non-interactive). Also implied when stdin is not a TTY.",
    )
    parser.add_argument(
        "--skip-free",
        action="store_true",
        help="Exclude free-proxy-list.net (default for menu / no-menu).",
    )
    parser.add_argument(
        "--skip-hide",
        action="store_true",
        help="Exclude hide.mn (default for menu / no-menu).",
    )
    parser.add_argument(
        "--skip-shiftytr",
        action="store_true",
        help="Exclude GitHub shiftytr/proxy-list (default for menu / no-menu).",
    )
    parser.add_argument(
        "--skip-speedx",
        action="store_true",
        help="Exclude TheSpeedX GitHub lists (default for menu / no-menu).",
    )
    parser.add_argument(
        "--skip-proxyscrape",
        action="store_true",
        help="Exclude ProxyScrape API (default for menu / no-menu).",
    )
    parser.add_argument(
        "--skip-geonode",
        action="store_true",
        help="Exclude Geonode API (default for menu / no-menu).",
    )
    parser.add_argument(
        "--skip-proxyscan",
        action="store_true",
        help="Exclude proxyscan.io (default for menu / no-menu). Same effect as --proxyscan-url -.",
    )
    parser.add_argument(
        "--geonode-pages",
        type=int,
        default=10,
        metavar="N",
        help="Max Geonode API pages per cycle (default: 10, limit 500 proxies per page).",
    )
    parser.add_argument(
        "--geonode-limit",
        type=int,
        default=500,
        metavar="N",
        help="Geonode limit per page (default: 500, API max 500).",
    )
    parser.add_argument(
        "--proxyscan-url",
        default="",
        metavar="URL",
        help=(
            "proxyscan.io API URL (default: built-in json query). "
            "Use - or none to skip only proxyscan (other extra sources still run)."
        ),
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(message)s",
    )

    output = Path(args.output.strip() or "proxies.txt")

    free_params = FreeProxyListJobParams(
        url=args.free_url.strip(),
        output_path=str(output),
        https_only=args.https_only,
        elite_only=args.elite_only,
        country=args.country_free.strip(),
        user_agents_path=args.user_agents.strip() or "user_agents.json",
        outbound_proxy_file=args.proxy_file.strip(),
        requests_ssl_verify=not args.no_ssl_verify,
        full_browser_headers=args.full_browser_headers,
        validate_proxies=False,
        check_url=args.check_url.strip(),
        check_timeout=args.check_timeout if args.check_timeout > 0 else 0.0,
        validate_workers=max(1, args.validate_workers),
    )
    hide_params = HideMnJobParams(
        url=args.hide_url.strip() or DEFAULT_HIDE_URL,
        output_path=str(output),
        max_pages=args.max_pages,
        page_step=max(1, args.page_step),
        http_only=True,
        socks_only=False,
        anonymity=args.anonymity.strip(),
        speed_max_ms=args.speed_max_ms,
        country=args.country_hide.strip(),
        user_agents_path=args.user_agents.strip() or "user_agents.json",
        outbound_proxy_file=args.proxy_file.strip(),
        requests_ssl_verify=not args.no_ssl_verify,
        full_browser_headers=args.full_browser_headers,
        validate_proxies=False,
        check_url=args.check_url.strip(),
        check_timeout=args.check_timeout if args.check_timeout > 0 else 0.0,
        validate_workers=max(1, args.validate_workers),
    )
    validate_params = ValidateProxyFileJobParams(
        file_path=str(output),
        check_url=args.check_url.strip(),
        check_timeout=args.check_timeout if args.check_timeout > 0 else 0.0,
        check_connect_timeout=(
            args.check_connect_timeout if args.check_connect_timeout > 0 else 0.0
        ),
        validate_workers=max(1, args.validate_workers),
        requests_ssl_verify=not args.no_ssl_verify,
    )

    proxyscan_url_arg = args.proxyscan_url.strip()
    if proxyscan_url_arg == "":
        proxyscan_u = DEFAULT_PROXYSCAN_URL
    elif proxyscan_url_arg in ("-", "none", "off"):
        proxyscan_u = ""
    else:
        proxyscan_u = proxyscan_url_arg

    extra_fetch_options: dict = {
        "full_browser_headers": args.full_browser_headers,
        "geonode_pages": max(0, args.geonode_pages),
        "geonode_limit": max(1, min(args.geonode_limit, 500)),
        "proxyscan_url": proxyscan_u,
    }
    extra_session = ScrapeSessionParams(
        user_agents_path=args.user_agents.strip() or "user_agents.json",
        outbound_proxy_file=args.proxy_file.strip(),
        requests_ssl_verify=not args.no_ssl_verify,
    )

    log = logger

    selection = default_selection_from_args(args)
    interactive = sys.stdin.isatty() and not args.no_menu
    if interactive:
        print(
            f"\nOutput file: {output.resolve()}\n"
            "Change inclusion with y/n. Defaults reflect your CLI flags.\n",
            flush=True,
        )
        selection = prompt_scrape_sources(selection)
    log.info("Source selection: %s", _selection_summary(selection))
    if not any(
        (
            selection.use_free,
            selection.use_hide,
            selection.use_shiftytr,
            selection.use_speedx,
            selection.use_proxyscrape,
            selection.use_geonode,
            selection.use_proxyscan,
        )
    ):
        log.warning(
            "All scrape sources disabled — each cycle will only run full-file validation."
        )

    log.info(
        "Continuous scrape → %s (merge on scrape, full-file validate each cycle). Ctrl+C to stop.",
        output.resolve(),
    )

    while True:
        try:
            run_cycle(
                sources=selection,
                free_params=free_params,
                hide_params=hide_params,
                validate_params=validate_params,
                extra_session=extra_session,
                extra_fetch_options=extra_fetch_options,
                log=log,
            )
        except requests.RequestException as e:
            log.error("Cycle failed (HTTP): %s", e)
        except ValueError as e:
            log.error("Cycle failed: %s", e)
        except OSError as e:
            log.error("Cycle failed (I/O): %s", e)
        except KeyboardInterrupt:
            log.info("Stopped.")
            return 0

        delay = max(0.0, args.sleep)
        if delay > 0:
            log.info("Sleeping %.1f s until next cycle …", delay)
            try:
                time.sleep(delay)
            except KeyboardInterrupt:
                log.info("Stopped.")
                return 0


if __name__ == "__main__":
    raise SystemExit(main())
