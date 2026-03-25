"""Load-test tabs: Common, HTTP, Browser."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QWidget,
)

from sendtraffic.gui.layout_helpers import pair_widgets


class CommonLoadPanel(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        form = QFormLayout(self)

        self.target_url = QLineEdit("https://example.com")
        form.addRow("Target URL", self.target_url)

        self.transport = QComboBox()
        self.transport.addItems(["requests", "browser"])
        form.addRow("Transport", self.transport)

        self.threads = QSpinBox()
        self.threads.setRange(1, 500)
        self.threads.setValue(4)
        form.addRow("Threads", self.threads)

        self.per_thread = QSpinBox()
        self.per_thread.setRange(1, 100_000)
        self.per_thread.setValue(10)
        form.addRow("Requests / sessions per thread", self.per_thread)

        self.match_proxy_total = QCheckBox(
            "Total requests (or browser sessions) = number of proxies in list"
        )
        self.match_proxy_total.setChecked(True)
        self.match_proxy_total.setToolTip(
            "Splits the proxy list across threads so the run performs one primary "
            "iteration per proxy, not threads × per-thread count. Link following is "
            "forced off so extra HTTP calls are not added."
        )
        form.addRow(self.match_proxy_total)

        row = QHBoxLayout()
        self.proxy_path = QLineEdit("proxies.txt")
        self.btn_browse_proxy = QPushButton("Browse…")
        row.addWidget(self.proxy_path)
        row.addWidget(self.btn_browse_proxy)
        wrap = QWidget()
        wrap.setLayout(row)
        form.addRow("Proxy list file", wrap)

        self.validate_proxies = QCheckBox("Validate proxies on load")
        self.validate_proxies.setChecked(True)
        form.addRow(self.validate_proxies)

        self.proxy_check_url = QLineEdit("https://httpbin.org/ip")
        self.proxy_check_url.setToolTip(
            "URL used to probe each proxy when validation on load is enabled."
        )
        form.addRow("Proxy check URL", self.proxy_check_url)

        self.proxy_check_timeout = QDoubleSpinBox()
        self.proxy_check_timeout.setRange(0.5, 120)
        self.proxy_check_timeout.setDecimals(1)
        self.proxy_check_timeout.setValue(5.0)
        form.addRow("Proxy check timeout (s)", self.proxy_check_timeout)

        self.ua_path = QLineEdit("user_agents.json")
        form.addRow("User-agents JSON", self.ua_path)

        preset_row = QHBoxLayout()
        self.btn_preset_load = QPushButton("Load preset…")
        self.btn_preset_save = QPushButton("Save preset…")
        preset_row.addWidget(self.btn_preset_load)
        preset_row.addWidget(self.btn_preset_save)
        preset_row.addStretch()
        pw = QWidget()
        pw.setLayout(preset_row)
        form.addRow("JSON preset", pw)


class HttpLoadPanel(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        form = QFormLayout(self)

        self.delay_lo = QDoubleSpinBox()
        self.delay_lo.setRange(0, 3600)
        self.delay_lo.setDecimals(2)
        self.delay_lo.setValue(1.0)
        self.delay_hi = QDoubleSpinBox()
        self.delay_hi.setRange(0, 3600)
        self.delay_hi.setDecimals(2)
        self.delay_hi.setValue(5.0)
        form.addRow(
            "Delay between requests (s) min / max",
            pair_widgets(self.delay_lo, self.delay_hi),
        )

        self.pre_lo = QDoubleSpinBox()
        self.pre_lo.setRange(0, 600)
        self.pre_lo.setDecimals(2)
        self.pre_lo.setValue(0.5)
        self.pre_hi = QDoubleSpinBox()
        self.pre_hi.setRange(0, 600)
        self.pre_hi.setDecimals(2)
        self.pre_hi.setValue(2.0)
        form.addRow(
            "Pre-request delay (s) min / max",
            pair_widgets(self.pre_lo, self.pre_hi),
        )

        self.timeout = QDoubleSpinBox()
        self.timeout.setRange(1, 600)
        self.timeout.setValue(10)
        form.addRow("Request timeout (s)", self.timeout)

        self.tor_p = QDoubleSpinBox()
        self.tor_p.setRange(0, 1)
        self.tor_p.setDecimals(2)
        self.tor_p.setSingleStep(0.05)
        self.tor_p.setValue(0.0)
        form.addRow("Tor probability (0 = off)", self.tor_p)

        self.file_proxy_p = QDoubleSpinBox()
        self.file_proxy_p.setRange(0, 1)
        self.file_proxy_p.setDecimals(2)
        self.file_proxy_p.setSingleStep(0.05)
        self.file_proxy_p.setValue(0.7)
        form.addRow("Use file proxy probability", self.file_proxy_p)

        self.follow_p = QDoubleSpinBox()
        self.follow_p.setRange(0, 1)
        self.follow_p.setDecimals(2)
        self.follow_p.setValue(0.3)
        form.addRow("Follow links probability", self.follow_p)

        self.allow_ext = QCheckBox("Allow external links")
        form.addRow(self.allow_ext)

        self.ssl = QComboBox()
        self.ssl.addItems(["verify (certifi / system)", "insecure (debug only)"])
        form.addRow("HTTPS verify", self.ssl)

        self.metrics_path = QLineEdit()
        self.metrics_path.setPlaceholderText(
            "optional: path to write JSON metrics after run (CLI: --metrics-json)"
        )
        form.addRow("Metrics JSON output", self.metrics_path)

        self.worker_session = QCheckBox(
            "One requests.Session per worker (keep-alive / cookies)"
        )
        self.worker_session.setChecked(True)
        self.worker_session.setToolTip(
            "More browser-like HTTP: connection reuse and cookie jar per thread."
        )
        form.addRow(self.worker_session)

        self.requests_sticky_identity = QCheckBox(
            "Sticky client identity per worker (UA + language + behavior)"
        )
        self.requests_sticky_identity.setChecked(False)
        self.requests_sticky_identity.setToolTip(
            "One User-Agent and matching Accept-Language per thread for the whole run. "
            "Off = rotate UA each request (legacy)."
        )
        form.addRow(self.requests_sticky_identity)

        self.requests_sticky_proxy = QCheckBox(
            "Sticky file proxy per worker (thread index mod proxy list)"
        )
        self.requests_sticky_proxy.setChecked(False)
        self.requests_sticky_proxy.setToolTip(
            "Each worker reuses the same proxy from your file when file proxies are used. "
            "Tor exit rotation is unchanged."
        )
        form.addRow(self.requests_sticky_proxy)

        self.requests_lognormal_delays = QCheckBox(
            "Log-normal HTTP think-time delays (clamped)"
        )
        self.requests_lognormal_delays.setChecked(False)
        self.requests_lognormal_delays.setToolTip(
            "More natural delay distribution than uniform random; cap from config / preset."
        )
        form.addRow(self.requests_lognormal_delays)

        self.throttle_retries = QSpinBox()
        self.throttle_retries.setRange(0, 50)
        self.throttle_retries.setValue(3)
        self.throttle_retries.setToolTip(
            "On HTTP 429/503, sleep (Retry-After or backoff) and retry this many times "
            "after the first attempt (0 = no retries)."
        )
        form.addRow("Throttle retries (429/503)", self.throttle_retries)

        self.throttle_cap = QDoubleSpinBox()
        self.throttle_cap.setRange(1, 3600)
        self.throttle_cap.setDecimals(1)
        self.throttle_cap.setValue(120.0)
        self.throttle_cap.setToolTip("Max seconds to wait for a single throttle sleep.")
        form.addRow("Throttle backoff cap (s)", self.throttle_cap)


class BrowserLoadPanel(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        form = QFormLayout(self)

        self.browser_start_url = QLineEdit()
        self.browser_start_url.setPlaceholderText(
            "empty = same as target URL (Common tab)"
        )
        form.addRow("Landing / start URL (optional)", self.browser_start_url)

        self.read_lo = QDoubleSpinBox()
        self.read_lo.setRange(0, 600)
        self.read_lo.setDecimals(1)
        self.read_lo.setValue(15.0)
        self.read_hi = QDoubleSpinBox()
        self.read_hi.setRange(0, 600)
        self.read_hi.setDecimals(1)
        self.read_hi.setValue(60.0)
        form.addRow(
            "Reading time on landing (s) min / max",
            pair_widgets(self.read_lo, self.read_hi),
        )

        self.scroll_style = QComboBox()
        self.scroll_style.addItems(["profile", "percentiles"])
        self.scroll_style.setToolTip(
            "profile: use random smooth/page scroll from behavior profiles. "
            "percentiles: pause at ~25%, 50%, 75% of page height."
        )
        form.addRow("Scroll style", self.scroll_style)

        self.lat_ms_lo = QDoubleSpinBox()
        self.lat_ms_lo.setRange(0, 30_000)
        self.lat_ms_lo.setDecimals(0)
        self.lat_ms_lo.setValue(0)
        self.lat_ms_hi = QDoubleSpinBox()
        self.lat_ms_hi.setRange(0, 30_000)
        self.lat_ms_hi.setDecimals(0)
        self.lat_ms_hi.setValue(0)
        self.lat_ms_hi.setToolTip("Synthetic delay before/after navigations (not real WAN).")
        form.addRow(
            "Extra latency (ms) min / max",
            pair_widgets(self.lat_ms_lo, self.lat_ms_hi),
        )

        self.timing_jitter = QDoubleSpinBox()
        self.timing_jitter.setRange(0, 5)
        self.timing_jitter.setDecimals(2)
        self.timing_jitter.setValue(0.25)
        self.timing_jitter.setToolTip("Extra random 0..jitter seconds added to waits.")
        form.addRow("Timing jitter (s)", self.timing_jitter)

        row_ud = QHBoxLayout()
        self.user_data_dir = QLineEdit()
        self.user_data_dir.setPlaceholderText("optional persistent Chrome profile dir")
        self.btn_browse_user_data = QPushButton("Browse…")
        row_ud.addWidget(self.user_data_dir)
        row_ud.addWidget(self.btn_browse_user_data)
        wud = QWidget()
        wud.setLayout(row_ud)
        form.addRow("User data dir (cookies/cache)", wud)

        row_parent = QHBoxLayout()
        self.user_data_parent = QLineEdit()
        self.user_data_parent.setPlaceholderText(
            "optional parent folder for one disposable profile per session"
        )
        self.btn_browse_user_data_parent = QPushButton("Browse…")
        row_parent.addWidget(self.user_data_parent)
        row_parent.addWidget(self.btn_browse_user_data_parent)
        wp = QWidget()
        wp.setLayout(row_parent)
        form.addRow("User data parent (ephemeral sessions)", wp)

        self.ref_p = QDoubleSpinBox()
        self.ref_p.setRange(0, 1)
        self.ref_p.setDecimals(2)
        self.ref_p.setSingleStep(0.05)
        self.ref_p.setValue(0.0)
        self.ref_p.setToolTip(
            "Chance to send a search-style Referer on the first document request (CDP)."
        )
        form.addRow("Referrer probability (0–1)", self.ref_p)

        self.internal_links_only = QCheckBox("Internal / same-host links only when clicking")
        self.internal_links_only.setChecked(True)
        form.addRow(self.internal_links_only)

        self.mobile_ua_p = QDoubleSpinBox()
        self.mobile_ua_p.setRange(0, 1)
        self.mobile_ua_p.setDecimals(2)
        self.mobile_ua_p.setSingleStep(0.05)
        self.mobile_ua_p.setValue(0.0)
        form.addRow("Mobile / tablet UA probability", self.mobile_ua_p)

        self.canvas_noise = QCheckBox("Canvas toDataURL noise (local variance testing)")
        form.addRow(self.canvas_noise)

        self.allow_double = QCheckBox("Allow double-click (low probability)")
        self.allow_right = QCheckBox("Allow right-click (low probability)")
        self.allow_form = QCheckBox("Allow form field typing (opt-in)")
        self.allow_media = QCheckBox("Allow video play/pause (opt-in)")
        self.dispatch_dom = QCheckBox("Dispatch resize/scroll/mousemove events (opt-in)")
        form.addRow(self.allow_double)
        form.addRow(self.allow_right)
        form.addRow(self.allow_form)
        form.addRow(self.allow_media)
        form.addRow(self.dispatch_dom)

        self.b_delay_lo = QDoubleSpinBox()
        self.b_delay_lo.setRange(0, 600)
        self.b_delay_lo.setValue(3)
        self.b_delay_hi = QDoubleSpinBox()
        self.b_delay_hi.setRange(0, 600)
        self.b_delay_hi.setValue(10)
        form.addRow(
            "Action delay (s) min / max",
            pair_widgets(self.b_delay_lo, self.b_delay_hi),
        )

        self.b_init_lo = QDoubleSpinBox()
        self.b_init_lo.setRange(0, 120)
        self.b_init_lo.setValue(2)
        self.b_init_hi = QDoubleSpinBox()
        self.b_init_hi.setRange(0, 120)
        self.b_init_hi.setValue(5)
        form.addRow(
            "Initial pause (s) min / max",
            pair_widgets(self.b_init_lo, self.b_init_hi),
        )

        self.b_sess_lo = QSpinBox()
        self.b_sess_lo.setRange(1, 86_400)
        self.b_sess_lo.setValue(10)
        self.b_sess_hi = QSpinBox()
        self.b_sess_hi.setRange(1, 86_400)
        self.b_sess_hi.setValue(600)
        self.b_sess_lo.setToolTip("Typical realistic session length: try 300–900 s (5–15 min).")
        self.b_sess_hi.setToolTip("Typical realistic session length: try 300–900 s (5–15 min).")
        form.addRow(
            "Session duration cap (s) floor / cap",
            pair_widgets(self.b_sess_lo, self.b_sess_hi),
        )

        self.headless = QCheckBox("Headless")
        self.humanize = QCheckBox("Humanize behavior")
        self.humanize.setChecked(True)
        self.rotate_fp = QCheckBox("Rotate fingerprint")
        self.rotate_fp.setChecked(True)
        self.block_tr = QCheckBox("Block trackers (GPU flags)")
        self.block_tr.setChecked(True)
        self.block_tr.setToolTip(
            "Disables GPU/WebGL in Chrome. WebGL fingerprint overrides are skipped when enabled."
        )
        self.disable_web_security = QCheckBox(
            "Disable web security (local mixed-content debug only)"
        )
        self.disable_web_security.setToolTip(
            "Adds --disable-web-security and --allow-running-insecure-content. "
            "Leave off for realistic HTTPS testing on authorized targets."
        )
        self.b_tor = QCheckBox("Browser: use Tor SOCKS (127.0.0.1:9050)")
        form.addRow(self.headless)
        form.addRow(self.humanize)
        form.addRow(self.rotate_fp)
        form.addRow(self.block_tr)
        form.addRow(self.disable_web_security)
        form.addRow(self.b_tor)

        self.chrome_ver = QLineEdit()
        self.chrome_ver.setPlaceholderText("empty = auto-detect major version")
        form.addRow("Chrome major version (optional)", self.chrome_ver)

        self.chromedriver_path = QLineEdit()
        self.chromedriver_path.setPlaceholderText("empty = webdriver-manager / PATH")
        self.btn_browse_chromedriver = QPushButton("Browse…")
        row = QHBoxLayout()
        row.addWidget(self.chromedriver_path)
        row.addWidget(self.btn_browse_chromedriver)
        ww = QWidget()
        ww.setLayout(row)
        form.addRow("ChromeDriver path (optional)", ww)

        self.chrome_browser_path = QLineEdit()
        self.chrome_browser_path.setPlaceholderText(
            "empty = auto (Google Chrome default install). Use for Chromium / portable Chrome."
        )
        self.btn_browse_chrome_browser = QPushButton("Browse…")
        row_b = QHBoxLayout()
        row_b.addWidget(self.chrome_browser_path)
        row_b.addWidget(self.btn_browse_chrome_browser)
        wb = QWidget()
        wb.setLayout(row_b)
        form.addRow("Chrome / Chromium browser (chrome.exe, optional)", wb)
