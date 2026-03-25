#!/usr/bin/env python3
"""
Fetch HTTP proxies from https://free-proxy-list.net/en/ (see [free-proxy-list.net](https://free-proxy-list.net/en/)).

HTML: ``div.table-responsive.fpl-list`` > ``table`` > ``tbody`` rows (8 columns).

Uses ``sendtraffic.proxy_scrape_jobs`` (same logic as the GUI tab). Default headers omit
``br`` in ``Accept-Encoding``. By default writes ``proxies.txt``; use ``-o -`` for stdout.

Default is to **validate** each proxy before save; use ``--no-validate`` to skip.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import requests

from sendtraffic.proxy_scrape_jobs import FreeProxyListJobParams, run_free_proxy_list_job

DEFAULT_URL = "https://free-proxy-list.net/en/"
logger = logging.getLogger(__name__)


def _default_validate_workers() -> int:
    n = os.cpu_count() or 8
    return min(32, max(4, n))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=DEFAULT_URL, help=f"List page URL (default: {DEFAULT_URL})")
    parser.add_argument(
        "-o",
        "--output",
        default="proxies.txt",
        help="Output file (default: proxies.txt). Use - for stdout.",
    )
    parser.add_argument("--https-only", action="store_true")
    parser.add_argument("--elite-only", action="store_true")
    parser.add_argument("--country", default="", metavar="CC")
    parser.add_argument("--user-agents", default="user_agents.json")
    parser.add_argument("--proxy-file", default="")
    parser.add_argument("--no-ssl-verify", action="store_true")
    parser.add_argument("--full-browser-headers", action="store_true")
    parser.add_argument(
        "--no-validate",
        action="store_true",
        help="Skip per-proxy checks (default is to validate).",
    )
    parser.add_argument("--check-url", default="")
    parser.add_argument("--check-timeout", type=float, default=0.0, metavar="SEC")
    parser.add_argument(
        "--validate-workers",
        type=int,
        default=_default_validate_workers(),
        metavar="N",
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(message)s",
    )

    params = FreeProxyListJobParams(
        url=args.url.strip(),
        output_path=args.output.strip() or "proxies.txt",
        https_only=args.https_only,
        elite_only=args.elite_only,
        country=args.country.strip(),
        user_agents_path=args.user_agents.strip() or "user_agents.json",
        outbound_proxy_file=args.proxy_file.strip(),
        requests_ssl_verify=not args.no_ssl_verify,
        full_browser_headers=args.full_browser_headers,
        validate_proxies=not args.no_validate,
        check_url=args.check_url.strip(),
        check_timeout=args.check_timeout if args.check_timeout > 0 else 0.0,
        validate_workers=max(1, args.validate_workers),
    )

    if args.no_validate:
        logger.warning("Writing without verification (--no-validate).")

    try:
        run_free_proxy_list_job(params, log=logger)
    except requests.RequestException as e:
        logger.error("HTTP failed: %s", e)
        return 1
    except ValueError as e:
        logger.error("%s", e)
        return 2
    except OSError as e:
        logger.error("%s", e)
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
