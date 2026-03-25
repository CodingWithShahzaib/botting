#!/usr/bin/env python3
"""
Fetch and merge only the *extra* public proxy sources (GitHub shiftytr + TheSpeedX http,
ProxyScrape http/https, Geonode, proxyscan.io HTTP/HTTPS). Does not run free-proxy-list.net, hide.mn, or
validation — use this to verify those feeds alone.

Example:
  python scripts/test_extra_proxy_sources.py -o _extra_test.txt -v
  python scripts/test_extra_proxy_sources.py --skip-geonode --skip-proxyscan -v
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sendtraffic.extra_proxy_list_sources import (
    DEFAULT_PROXYSCAN_URL,
    ScrapeSessionParams,
    run_extra_public_proxy_fetches,
)


def _line_count(path: Path) -> int:
    if not path.is_file():
        return 0
    n = 0
    for raw in path.read_text(encoding="utf-8").splitlines():
        s = raw.strip()
        if s and not s.startswith("#"):
            n += 1
    return n


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "-o",
        "--output",
        default="extra_proxies_test.txt",
        help="Merge destination (default: extra_proxies_test.txt). Created if missing.",
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    parser.add_argument("--no-ssl-verify", action="store_true")
    parser.add_argument("--full-browser-headers", action="store_true")
    parser.add_argument("--user-agents", default="user_agents.json")
    parser.add_argument("--proxy-file", default="", help="Optional outbound proxy for fetches")
    parser.add_argument("--geonode-pages", type=int, default=2, metavar="N")
    parser.add_argument("--geonode-limit", type=int, default=100, metavar="N")
    parser.add_argument(
        "--proxyscan-url",
        default="",
        help="proxyscan API URL (default: built-in). Use - or none to skip proxyscan.",
    )
    parser.add_argument("--skip-shiftytr", action="store_true")
    parser.add_argument("--skip-speedx", action="store_true")
    parser.add_argument("--skip-proxyscrape", action="store_true")
    parser.add_argument("--skip-geonode", action="store_true")
    parser.add_argument(
        "--fresh-file",
        action="store_true",
        help="Delete output file before fetch so you only see lines from this run.",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(message)s",
    )
    log = logging.getLogger("test_extra_sources")

    out = Path(args.output.strip() or "extra_proxies_test.txt")
    if args.fresh_file and out.is_file():
        out.unlink()
    if not out.parent.is_dir():
        out.parent.mkdir(parents=True, exist_ok=True)
    if not out.is_file():
        out.write_text("", encoding="utf-8")

    proxyscan_arg = args.proxyscan_url.strip()
    if proxyscan_arg in ("",):
        proxyscan_u = DEFAULT_PROXYSCAN_URL
        skip_proxyscan = False
    elif proxyscan_arg in ("-", "none", "off"):
        proxyscan_u = ""
        skip_proxyscan = True
    else:
        proxyscan_u = proxyscan_arg
        skip_proxyscan = False

    before = _line_count(out)
    session = ScrapeSessionParams(
        user_agents_path=args.user_agents.strip() or "user_agents.json",
        outbound_proxy_file=args.proxy_file.strip(),
        requests_ssl_verify=not args.no_ssl_verify,
    )

    log.info("Writing merged proxies to %s", out.resolve())
    run_extra_public_proxy_fetches(
        str(out),
        session,
        log=log,
        full_browser_headers=args.full_browser_headers,
        geonode_max_pages=max(0, args.geonode_pages),
        geonode_limit=max(1, min(args.geonode_limit, 500)),
        proxyscan_url=proxyscan_u,
        skip_proxyscan=skip_proxyscan,
        skip_shiftytr=args.skip_shiftytr,
        skip_speedx=args.skip_speedx,
        skip_proxyscrape=args.skip_proxyscrape,
        skip_geonode=args.skip_geonode,
    )
    after = _line_count(out)
    log.info("Done. Non-comment lines: %d before -> %d after (+%d)", before, after, after - before)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
