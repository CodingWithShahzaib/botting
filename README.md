# sendtraffic

Python toolkit for **configurable HTTP and browser-based load generation** against a target URL, with **proxy lists**, optional **Tor**, a **desktop GUI** (PySide6), and **proxy scraping / validation / overview** helpers. The default entry point opens the GUI; a small CLI runner is available for headless use.

---

## Important: authorized use only

Use this software **only on systems and endpoints you own or have explicit written permission to test**. Generating traffic against third-party sites without authorization may violate law and site terms of service. The application window is labeled for **authorized use only**; treat that as a hard requirement, not a suggestion.

---

## Features

### Load generation

| Area | What it does |
|------|----------------|
| **Transports** | **`requests`** — threaded HTTP client with sessions-style behavior (GET / HEAD / POST mix, timeouts, optional link following). **`browser`** — **undetected Chrome** (Selenium + `undetected-chromedriver`) with per-session navigation and dwell time. |
| **Concurrency** | Multiple **worker threads**, with **staggered start** delays to avoid thundering herds (different ranges for HTTP vs browser). |
| **Work sizing** | Configure **threads** and **requests or browser sessions per thread**, or enable **“total work matches proxy count”** so aggregate iterations/sessions align with the number of loaded proxies (split evenly across threads). |
| **Timing** | **Pre-request delay**, **between-request delay** (HTTP), **browser initial pause**, **browser delay range**, and **session floor/cap** (browser) for pacing. |
| **Cancellation** | **Stop** from the GUI interrupts workers via a shared cancel event. |

### Proxies and anonymity

| Area | What it does |
|------|----------------|
| **Proxy file** | Load proxies from a text file (default **`proxies.txt`**): one URL per line; **`http://`**, **`socks5://`** / **`socks5h://`**, optional **`user:pass@host:port`**. Lines without a scheme get **`http://`** prepended. |
| **Validation on load** | Optionally **probe each proxy** against a check URL (default **`https://httpbin.org/ip`**) before use; timeouts configurable. |
| **Tor (HTTP mode)** | Configurable **probability** of routing a request through **SOCKS5h** to **`127.0.0.1:9050`**; optional **NEWNYM** via **stem** on the **control port** (default **9051**). |
| **Tor (browser mode)** | **`use_tor`** makes the browser use **SOCKS5** to Tor instead of file proxies, with optional **NEWNYM** during runs. |
| **Mixed routing (HTTP)** | Tunable probabilities for **Tor**, **file proxy**, or **direct** (no proxy) per request. |

### HTTP (`requests`) transport — behavior and fingerprinting

| Area | What it does |
|------|----------------|
| **User-Agent pool** | **`fake-useragent`** plus a persisted pool in **`user_agents.json`** (size configurable); occasional random UA injection. |
| **Headers** | Browser-like **Accept**, **Sec-Fetch-\***, **Referer** (search engines + target origin), **Cache-Control**. **Accept-Language** and **navigator-style platform** are chosen from the same fingerprint row. |
| **Client Hints** | **Sec-CH-UA** / **Sec-CH-UA-Mobile** / **Sec-CH-UA-Platform** are sent only for **Chromium-family** user agents, with major version parsed from the UA (omitted for Firefox/Safari-style strings to avoid mismatches). |
| **Worker session** | Optional **one `requests.Session` per worker** (default on) for keep-alive and cookies. |
| **Throttling** | On **429** / **503**, optional **Retry-After** or exponential backoff and retries (configurable). |
| **Behavior simulation** | Light **delay patterns** inspired by typing / mouse / scroll profiles (time-based, not real input). |
| **Target URL traffic** | Mostly **GET/HEAD**, some **POST** with random form fields; optional **random query parameters**. |
| **Link following** | Configurable chance to **parse HTML** (BeautifulSoup), pick **same-origin** links (or allow **external**), and issue follow-up requests. |
| **TLS** | On Windows, **`certifi`** plus **`pip-system-certs`** integration reduces common **`SSL: CERTIFICATE_VERIFY_FAILED`** issues. Verification can be set to a **custom CA bundle** or disabled for debugging only (**insecure**). |

### Browser transport — automation and stealth

| Area | What it does |
|------|----------------|
| **Driver** | **`undetected-chromedriver`** with **`webdriver-manager`** for driver resolution; **thread lock** around UC startup to avoid patch races. |
| **Stealth / fingerprint** | CDP-injected script to tweak **`navigator`** properties; **user-agent**, **window size**, **proxy server**, and optional **tracker blocking** via request blocking. **`navigator.languages`** and **`--lang`** follow the same locale row as **timezone** (e.g. Tokyo → `ja-JP`). |
| **Humanization** | Optional **random browsing behavior** during the session (scroll / interaction helpers). |
| **Session model** | Opens Chrome, loads the **target URL**, then loops for a **random session duration** (between floor and cap) with periodic revisits and delays. |
| **Chrome paths** | Optional **Chrome/Chromium binary path** and **chromedriver path**, plus optional **major Chrome version** hint for UC. |
| **Headless** | Configurable **headless** operation. |
| **Web security flags** | **`--disable-web-security`** / **`--allow-running-insecure-content`** are **off by default**; enable only for **local mixed-content debugging** on stacks you control. |

### Desktop GUI (default: `python -m sendtraffic`)

Tabbed interface including:

| Tab | Purpose |
|-----|---------|
| **Common** | Target URL, transport (**requests** / **browser**), threads, per-thread count, proxy file path, match-total-to-proxy-count, Tor and file-proxy probabilities (HTTP), user-agent file, validation toggles, SSL verify options, start/stop with **live log**. |
| **HTTP (requests)** | Delays, timeouts, worker **Session**, **429/503** retries, link-following, Tor renewal, etc. |
| **Browser** | Headless, humanize, fingerprint rotation, tracker block, optional **disable web security** (debug), Tor-only browser mode, session timing, Chrome paths. |
| **Validate proxies** | Read a proxy file and **check each line** against a URL with **parallel workers**; reports valid vs invalid lines. |
| **Proxy overview** | Scan every line in a list file for **exit IP**, **latency**, and optional **geolocation** (parallel workers). |

### CLI scripts

| Script | Role |
|--------|------|
| **`scripts/scrape_free_proxy_list_net.py`** | Command-line driver for **free-proxy-list.net** (output file, validation workers, filters). |
| **`scripts/scrape_hide_mn_proxy_list.py`** | Command-line driver for **hide.mn** multi-page scrape. |
| **`scripts/continuous_proxy_scrape.py`** | **Loop**: same sources as above, then **validate every line** and rewrite. **Interactive menu** (y/n per source) runs **once at startup** when stdin is a **TTY**; use **`--no-menu`** or pipes/cron to skip prompts. **`--skip-free`**, **`--skip-hide`**, **`--skip-shiftytr`**, **`--skip-speedx`**, **`--skip-proxyscrape`**, **`--skip-geonode`**, **`--skip-proxyscan`**, and **`--no-extra-sources`** set the defaults for the menu (or the final selection with **`--no-menu`**). **`--geonode-pages 0`** disables Geonode pagination; **`--proxyscan-url -`** disables proxyscan URL. Sleep **120** s between cycles; **Ctrl+C** to exit. |
| **`scripts/test_extra_proxy_sources.py`** | **One-shot test** of the **extra public sources only** (same merge logic as the continuous scraper, but **no** free-proxy-list.net, hide.mn, or validation). Use **`--fresh-file`** to start from an empty output file; **`--skip-*`** flags to isolate feeds; **`--geonode-pages`**, **`--proxyscan-url`**, **`--verbose`**. See script **`--help`**. |

### Library / headless runner

| Entry | Role |
|-------|------|
| **`python -m sendtraffic.runner`** | Runs **`run_load_test(Config())`** with **INFO** logging — useful as a minimal headless harness; customize by editing **`Config`** in code or extending the module. |

### Tests

- **`pytest`** suite under **`tests/`** (see **`pytest.ini`**).
- **`integration`** marker exists for tests that hit the network (e.g. **httpbin.org**).
- **`extra_proxy_list_sources`** JSON/text parsers are covered by unit tests (no live fetch required).

---

## Requirements

- **Python 3.10+** recommended (as used by typical current stacks for these dependencies).
- See **`requirements.txt`** for pinned minimum versions, including:

  - **`requests`**, **`certifi`**, **`pip-system-certs`**
  - **`beautifulsoup4`**, **`fake-useragent`**
  - **`PySocks`**, **`stem`** (Tor control)
  - **`selenium`**, **`undetected-chromedriver`**, **`webdriver-manager`**
  - **`PySide6`** (GUI)
  - **`pytest`** (development / CI)

**Browser mode** additionally requires a **Chrome/Chromium** installation compatible with **undetected-chromedriver** on your platform.

**Tor features** require a local **Tor** instance listening on the configured SOCKS and control ports.

---

## Installation

```bash
cd /path/to/botting
python -m venv .venv
# Windows:
.venv\Scripts\activate
# Unix:
# source .venv/bin/activate

pip install -r requirements.txt
```

Optional: copy or create **`proxies.txt`** (one proxy URL per line) and **`user_agents.json`** (will be created/extended automatically when needed).

---

## Quick start

**GUI (default):**

```bash
python -m sendtraffic
```

**Headless sample (default config in code):**

```bash
python -m sendtraffic.runner
```

**Scrape proxies (examples):**

```bash
python scripts/scrape_free_proxy_list_net.py --help
python scripts/scrape_hide_mn_proxy_list.py --help
```

**Continuous scrape + full-file validation (HTML scrapers + public APIs, merge then prune dead proxies):**

```bash
python scripts/continuous_proxy_scrape.py -o proxies.txt          # prompts for sources if terminal
python scripts/continuous_proxy_scrape.py --no-menu -o proxies.txt # no prompt; all defaults on
python scripts/continuous_proxy_scrape.py --no-menu --skip-geonode --skip-proxyscan -o proxies.txt
python scripts/continuous_proxy_scrape.py --sleep 300 -v
python scripts/continuous_proxy_scrape.py --help
```

**Test only the extra public sources** (shiftytr, TheSpeedX http list, ProxyScrape http/https, Geonode, proxyscan http/https — no validation):

```bash
python scripts/test_extra_proxy_sources.py --help
python scripts/test_extra_proxy_sources.py -o extra_proxies_test.txt --fresh-file -v
python scripts/test_extra_proxy_sources.py -o extra_proxies_test.txt --fresh-file --geonode-pages 1 --proxyscan-url - -v
```

**Run tests:**

```bash
pytest
```

---

## Configuration reference

Runtime behavior is driven by **`sendtraffic.config.Config`** (dataclass). Notable fields include:

- **`transport`**: `"requests"` | `"browser"`
- **`target_url`**, **`threads`**, **`requests_per_thread`**
- **`delay_range_sec`**, **`pre_request_delay_sec`**, **`request_timeout_sec`**
- **`proxy_list_path`**, **`validate_proxies_on_load`**, **`proxy_check_url`**, **`proxy_check_timeout_sec`**
- **`total_requests_match_proxy_count`**
- **`tor_probability`**, **`tor_proxies`**, **`tor_control_port`**, **`tor_renew_probability`**
- **`use_file_proxy_probability`**, **`follow_links_probability`**, **`allow_external_links`**, **`max_links_per_page`**
- **`requests_ssl_verify`**: `True` (certifi bundle), `False` (insecure), or path to a PEM bundle
- **Browser**: **`headless`**, **`humanize_behavior`**, **`rotate_fingerprint`**, **`block_trackers`**, **`use_tor`**, **`browser_*`** timing fields, **`chrome_*`** paths

The GUI maps these options to widgets per tab; advanced or experimental options may still be set in code.

---

## Project layout (high level)

| Path | Description |
|------|-------------|
| **`sendtraffic/`** | Main package: **`config`**, **`generator`** (HTTP), **`runner`**, **`proxy`**, **`ssl_util`**, **`user_agents`**, scrape modules, **`proxy_overview`**, **`proxy_scrape_jobs`**, **`extra_proxy_list_sources`** (public GitHub/API proxy list fetch + merge). |
| **`sendtraffic/browser/`** | Browser transport: **driver factory**, **fingerprints**, **interaction**, **profiles**, **`BrowserTrafficGenerator`**. |
| **`sendtraffic/gui/`** | PySide6 **main window**, **worker threads**, **logging bridge**, proxy job threads. |
| **`scripts/`** | CLI wrappers: **`continuous_proxy_scrape.py`** (loop), **`test_extra_proxy_sources.py`** (extra sources only), **`scrape_*`**, etc. |
| **`tests/`** | Pytest tests. |
| **`proxies.txt`** | Default proxy list (user-supplied). |
| **`user_agents.json`** | Persisted UA pool (auto-maintained). |

---

## Troubleshooting

- **SSL errors on Windows**: Ensure **`certifi`** and **`pip-system-certs`** are installed; keep **`requests_ssl_verify`** enabled unless you are debugging on a closed network.
- **No proxies loaded**: Check **`proxies.txt`** path, line format, and whether **validation on load** is filtering everything out (try disabling validation or fixing the check URL).
- **Browser mode fails to start**: Verify Chrome is installed; try setting **`chrome_browser_executable_path`** / **`chrome_driver_executable_path`** in **`Config`** or the GUI.
- **Tor not rotating**: Confirm Tor’s **control port** is enabled and **stem** can authenticate (cookie auth / password as per your `torrc`).
- **Public proxy APIs flaky or 404**: Feeds (**proxyscan.io**, empty **ProxyScrape** batches, rate limits) may warn in logs; use **`scripts/test_extra_proxy_sources.py`** with **`--skip-proxyscan`** or **`--proxyscan-url -`** and per-source **`--skip-*`** flags to narrow the run. **`continuous_proxy_scrape.py`** continues the cycle even when individual fetches fail.

---

## License

Add a **`LICENSE`** file if you intend to distribute this repository; none is assumed here.
