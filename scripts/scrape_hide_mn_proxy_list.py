#!/usr/bin/env python3
"""
Fetch proxies from https://hide.mn/en/proxy-list/ ([hidemy.name](https://hide.mn/en/proxy-list/)).

Uses ``sendtraffic.proxy_scrape_jobs``. By default only **HTTP/HTTPS** rows are kept
(``ip:port`` lines). Use ``--socks-only`` for SOCKS-only lists, or ``--include-socks`` for
HTTP and SOCKS mixed. Pagination beyond page 1 often hits Cloudflare.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import requests

from sendtraffic.proxy_scrape_jobs import HideMnJobParams, run_hide_mn_job

DEFAULT_URL = "https://hide.mn/en/proxy-list/"
logger = logging.getLogger(__name__)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("-o", "--output", default="proxies.txt")
    parser.add_argument("--max-pages", type=int, default=1, metavar="N")
    parser.add_argument("--page-step", type=int, default=64, metavar="N")
    parser.add_argument(
        "--include-socks",
        action="store_true",
        help="Include SOCKS rows (mixed with HTTP). Default is HTTP-only.",
    )
    parser.add_argument(
        "--socks-only",
        action="store_true",
        help="Only SOCKS4/SOCKS5 rows (written as socks4:// / socks5://).",
    )
    parser.add_argument("--anonymity", default="")
    parser.add_argument("--speed-max-ms", type=int, default=0, metavar="MS")
    parser.add_argument("--country", default="")
    parser.add_argument("--user-agents", default="user_agents.json")
    parser.add_argument("--proxy-file", default="")
    parser.add_argument("--no-ssl-verify", action="store_true")
    parser.add_argument("--full-browser-headers", action="store_true")
    parser.add_argument("--validate", action="store_true")
    parser.add_argument("--check-url", default="")
    parser.add_argument("--check-timeout", type=float, default=0.0, metavar="SEC")
    parser.add_argument("--validate-workers", type=int, default=1, metavar="N")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(message)s",
    )

    if args.socks_only and args.include_socks:
        print("Cannot use both --socks-only and --include-socks", file=sys.stderr)
        return 2

    if args.socks_only:
        http_only, socks_only = False, True
    elif args.include_socks:
        http_only, socks_only = False, False
    else:
        http_only, socks_only = True, False

    params = HideMnJobParams(
        url=args.url.strip() or DEFAULT_URL,
        output_path=args.output.strip() or "proxies.txt",
        max_pages=args.max_pages,
        page_step=max(1, args.page_step),
        http_only=http_only,
        socks_only=socks_only,
        anonymity=args.anonymity.strip(),
        speed_max_ms=args.speed_max_ms,
        country=args.country.strip(),
        user_agents_path=args.user_agents.strip() or "user_agents.json",
        outbound_proxy_file=args.proxy_file.strip(),
        requests_ssl_verify=not args.no_ssl_verify,
        full_browser_headers=args.full_browser_headers,
        validate_proxies=args.validate,
        check_url=args.check_url.strip(),
        check_timeout=args.check_timeout if args.check_timeout > 0 else 0.0,
        validate_workers=max(1, args.validate_workers),
    )

    try:
        run_hide_mn_job(params, log=logger)
    except ValueError as e:
        logger.error("%s", e)
        return 2
    except RuntimeError as e:
        logger.error("%s", e)
        return 3
    except requests.RequestException as e:
        logger.error("HTTP failed: %s", e)
        return 1
    except OSError as e:
        logger.error("%s", e)
        return 4
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
