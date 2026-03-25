"""Main window: configure load test, start/stop, log output."""

from __future__ import annotations

import logging
import shutil
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any, Literal, cast

from sendtraffic.gui.proxy_scrape_thread import (
    ProxyOverviewThread,
    ProxyValidateThread,
)
from sendtraffic.proxy_scrape_jobs import ValidateProxyFileJobParams

from PySide6.QtCore import Slot
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from sendtraffic.browser.generator import BrowserTrafficGenerator
from sendtraffic.config import Config
from sendtraffic.generator import TrafficGenerator
from sendtraffic.gui.layout_helpers import wrap_scroll
from sendtraffic.gui.logging_bridge import LogEmitter, QtLogHandler
from sendtraffic.gui.panels import (
    BrowserLoadPanel,
    CommonLoadPanel,
    HttpLoadPanel,
    ProxyOverviewPanel,
    ValidateProxiesPanel,
)
from sendtraffic.gui.worker import LoadTestThread
from sendtraffic.preset import load_preset_path, save_preset_path


def _read_proxy_lines(path: str) -> tuple[list[str], str | None]:
    """Non-comment, non-blank lines from a proxy list file. Returns (lines, error)."""
    p = Path(path.strip() or "proxies.txt")
    if not p.is_file():
        return [], f"File not found: {p}"
    lines: list[str] = []
    for raw in p.read_text(encoding="utf-8").splitlines():
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        lines.append(s)
    if not lines:
        return [], "No proxy lines (file is empty or only comments)."
    return lines, None


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("sendtraffic — load test (authorized use only)")
        self.resize(920, 720)

        self._worker: LoadTestThread | None = None
        self._validate_worker: ProxyValidateThread | None = None
        self._overview_worker: ProxyOverviewThread | None = None
        self._generator: Any = None
        self._preset_base: Config | None = None
        self._log_emitter = LogEmitter()
        self._log_emitter.message.connect(self._append_log)
        self._qt_handler = QtLogHandler(self._log_emitter)
        self._qt_handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
        self._qt_handler.setLevel(logging.INFO)

        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)

        self._common = CommonLoadPanel()
        self._http = HttpLoadPanel()
        self._browser = BrowserLoadPanel()
        self._val = ValidateProxiesPanel()
        self._ov = ProxyOverviewPanel()

        tabs = QTabWidget()
        tabs.addTab(wrap_scroll(self._common), "Common")
        tabs.addTab(wrap_scroll(self._http), "HTTP (requests)")
        tabs.addTab(wrap_scroll(self._browser), "Browser")
        tabs.addTab(wrap_scroll(self._val), "Validate proxies")
        tabs.addTab(self._ov, "Proxy overview")
        layout.addWidget(tabs)

        self._common.btn_browse_proxy.clicked.connect(self._browse_proxy)
        self._common.btn_preset_load.clicked.connect(self._on_load_preset)
        self._common.btn_preset_save.clicked.connect(self._on_save_preset)
        self._browser.btn_browse_chromedriver.clicked.connect(self._browse_chromedriver)
        self._browser.btn_browse_chrome_browser.clicked.connect(
            self._browse_chrome_browser
        )
        self._browser.btn_browse_user_data.clicked.connect(
            self._browse_browser_user_data_dir
        )
        self._browser.btn_browse_user_data_parent.clicked.connect(
            self._browse_browser_user_data_parent
        )
        self._val.btn_browse.clicked.connect(self._browse_validate_proxy_file)
        self._val.btn_run.clicked.connect(self._on_validate_proxies)
        self._ov.btn_browse.clicked.connect(self._browse_overview_file)
        self._ov.btn_reload.clicked.connect(self._on_overview_reload_hint)
        self._ov.btn_scan.clicked.connect(self._on_overview_scan)

        log_box = QGroupBox("Log")
        log_l = QVBoxLayout(log_box)

        self._log = QPlainTextEdit()
        self._log.setReadOnly(True)
        self._log.setMaximumBlockCount(8000)
        self._log.setFont(self._log.font())
        log_l.addWidget(self._log)

        btn_row = QHBoxLayout()
        self._btn_start = QPushButton("Start")
        self._btn_stop = QPushButton("Stop")
        self._btn_stop.setEnabled(False)
        self._btn_clear = QPushButton("Clear log")
        self._btn_start.clicked.connect(self._on_start)
        self._btn_stop.clicked.connect(self._on_stop)
        self._btn_clear.clicked.connect(self._log.clear)
        btn_row.addWidget(self._btn_start)
        btn_row.addWidget(self._btn_stop)
        btn_row.addWidget(self._btn_clear)
        btn_row.addStretch()
        log_l.addLayout(btn_row)
        layout.addWidget(log_box)

        self._apply_logging()

    def _refresh_secondary_buttons(self) -> None:
        load_busy = self._worker is not None and self._worker.isRunning()
        validate_busy = (
            self._validate_worker is not None and self._validate_worker.isRunning()
        )
        overview_busy = (
            self._overview_worker is not None and self._overview_worker.isRunning()
        )
        busy = load_busy or validate_busy or overview_busy
        self._btn_start.setEnabled(not busy)
        self._val.btn_run.setEnabled(not busy)
        self._ov.btn_scan.setEnabled(not busy)
        self._ov.btn_reload.setEnabled(not busy)
        self._btn_stop.setEnabled(busy)

    def _apply_logging(self) -> None:
        root = logging.getLogger()
        if self._qt_handler not in root.handlers:
            root.addHandler(self._qt_handler)
        root.setLevel(logging.INFO)

    def _browse_validate_proxy_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Proxy list", "", "Text (*.txt);;All (*)")
        if path:
            self._val.file_path.setText(path)

    def _browse_overview_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Proxy list", "", "Text (*.txt);;All (*)")
        if path:
            self._ov.file_path.setText(path)

    def _on_overview_reload_hint(self) -> None:
        path = self._ov.file_path.text().strip() or "proxies.txt"
        lines, err = _read_proxy_lines(path)
        if err:
            QMessageBox.warning(self, "Proxy list", err)
            return
        self._append_log(f"Proxy overview: {len(lines)} proxy line(s) in {path}.")

    def _clear_overview_table(self) -> None:
        self._ov.table.setRowCount(0)

    def _fill_overview_table(self, rows: list[dict[str, Any]]) -> None:
        self._ov.table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            line = str(r.get("line", ""))
            display = line if len(line) <= 72 else line[:69] + "…"
            it0 = QTableWidgetItem(display)
            it0.setToolTip(line)
            self._ov.table.setItem(i, 0, it0)
            ok = r.get("ok")
            st = "OK" if ok else "FAIL"
            self._ov.table.setItem(i, 1, QTableWidgetItem(st))
            self._ov.table.setItem(i, 2, QTableWidgetItem(str(r.get("exit_ip") or "")))
            self._ov.table.setItem(i, 3, QTableWidgetItem(str(r.get("country") or "")))
            self._ov.table.setItem(i, 4, QTableWidgetItem(str(r.get("city") or "")))
            lat = r.get("latency_ms")
            self._ov.table.setItem(
                i, 5, QTableWidgetItem("" if lat is None else str(lat))
            )
            self._ov.table.setItem(i, 6, QTableWidgetItem(str(r.get("isp") or "")))
            err = str(r.get("error") or "")
            err_disp = err if len(err) <= 96 else err[:93] + "…"
            itn = QTableWidgetItem(err_disp)
            itn.setToolTip(err)
            self._ov.table.setItem(i, 7, itn)

    def _browse_proxy(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Proxy list", "", "Text (*.txt);;All (*)"
        )
        if path:
            self._common.proxy_path.setText(path)

    def _ssl_verify_bool(self) -> bool:
        return self._http.ssl.currentIndex() == 0

    def _on_validate_proxies(self) -> None:
        if self._worker and self._worker.isRunning():
            QMessageBox.warning(self, "Busy", "Stop the load test before validating proxies.")
            return
        if self._overview_worker and self._overview_worker.isRunning():
            QMessageBox.warning(
                self, "Busy", "Wait for proxy overview scan to finish."
            )
            return
        if self._validate_worker and self._validate_worker.isRunning():
            return
        fp = self._val.file_path.text().strip() or "proxies.txt"
        params = ValidateProxyFileJobParams(
            file_path=fp,
            check_url=self._val.check_url.text().strip(),
            check_timeout=(
                self._val.check_timeout.value()
                if self._val.check_timeout.value() > 0
                else 0.0
            ),
            validate_workers=self._val.workers.value(),
            requests_ssl_verify=self._ssl_verify_bool(),
        )
        self._validate_worker = ProxyValidateThread(params, self)
        self._validate_worker.finished_ok.connect(self._on_validate_finished_ok)
        self._validate_worker.failed.connect(self._on_validate_failed)
        self._append_log("— Proxy file validation started —")
        self._validate_worker.start()
        self._refresh_secondary_buttons()

    def _on_overview_scan(self) -> None:
        if self._worker and self._worker.isRunning():
            QMessageBox.warning(
                self, "Busy", "Stop the load test before scanning proxies."
            )
            return
        if self._validate_worker and self._validate_worker.isRunning():
            QMessageBox.warning(
                self, "Busy", "Wait for proxy validation to finish."
            )
            return
        if self._overview_worker and self._overview_worker.isRunning():
            return
        path = self._ov.file_path.text().strip() or "proxies.txt"
        lines, err = _read_proxy_lines(path)
        if err:
            QMessageBox.warning(self, "Proxy overview", err)
            return
        if not lines:
            QMessageBox.warning(
                self, "Proxy overview", "No proxy lines to scan (empty or comments only)."
            )
            return
        timeout = (
            self._ov.timeout.value()
            if self._ov.timeout.value() > 0
            else 12.0
        )
        self._overview_worker = ProxyOverviewThread(
            lines,
            timeout,
            self._ssl_verify_bool(),
            self._ov.geo_host.isChecked(),
            self._ov.geo_exit.isChecked(),
            self._ov.workers.value(),
            self,
        )
        self._overview_worker.finished_ok.connect(self._on_overview_finished_ok)
        self._overview_worker.failed.connect(self._on_overview_failed)
        self._overview_worker.progress_line.connect(self._append_log)
        self._clear_overview_table()
        self._append_log("— Proxy overview scan started —")
        self._overview_worker.start()
        self._refresh_secondary_buttons()

    @Slot(object)
    def _on_overview_finished_ok(self, payload: object) -> None:
        self._overview_worker = None
        self._refresh_secondary_buttons()
        rows = cast(list[dict[str, Any]], payload)
        self._fill_overview_table(rows)
        self._append_log("— Proxy overview scan finished —")

    @Slot(str)
    def _on_overview_failed(self, tb: str) -> None:
        self._append_log(tb)
        self._overview_worker = None
        self._refresh_secondary_buttons()

    @Slot(object)
    def _on_validate_finished_ok(self, payload: object) -> None:
        self._validate_worker = None
        self._refresh_secondary_buttons()
        self._append_log("— Validate finished —")
        d = cast(dict[str, Any], payload)
        path = d["path"]
        valid = cast(list[str], d["valid"])
        invalid = cast(list[str], d["invalid"])
        skipped = cast(int, d["skipped"])
        if not invalid:
            QMessageBox.information(
                self,
                "Validate proxies",
                f"All {len(valid)} proxies responded OK.\n"
                f"({skipped} blank/comment lines were not tested.)",
            )
            return
        r = QMessageBox.question(
            self,
            "Remove failed proxies?",
            f"{len(valid)} working, {len(invalid)} failed or unparseable.\n"
            f"({skipped} blank/comment lines were not tested.)\n\n"
            f"Rewrite the file so it only contains working proxies?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if r != QMessageBox.StandardButton.Yes:
            return
        p = Path(path)
        try:
            if self._val.backup.isChecked():
                shutil.copy2(p, p.with_name(p.name + ".bak"))
            body = "\n".join(valid) + ("\n" if valid else "")
            p.write_text(body, encoding="utf-8")
            self._append_log(f"Wrote {len(valid)} lines to {path}")
        except OSError as e:
            QMessageBox.warning(self, "Write failed", str(e))

    @Slot(str)
    def _on_validate_failed(self, tb: str) -> None:
        self._append_log(tb)
        self._validate_worker = None
        self._refresh_secondary_buttons()

    def _apply_preset_to_ui(self, c: Config) -> None:
        self._common.transport.setCurrentText(c.transport)
        self._common.target_url.setText(c.target_url)
        self._common.threads.setValue(c.threads)
        self._common.per_thread.setValue(c.requests_per_thread)
        self._common.match_proxy_total.setChecked(c.total_requests_match_proxy_count)
        self._common.proxy_path.setText(c.proxy_list_path)
        self._common.validate_proxies.setChecked(c.validate_proxies_on_load)
        self._common.proxy_check_url.setText(c.proxy_check_url)
        self._common.proxy_check_timeout.setValue(float(c.proxy_check_timeout_sec))
        self._common.ua_path.setText(c.user_agents_path)
        self._http.delay_lo.setValue(c.delay_range_sec[0])
        self._http.delay_hi.setValue(c.delay_range_sec[1])
        self._http.pre_lo.setValue(c.pre_request_delay_sec[0])
        self._http.pre_hi.setValue(c.pre_request_delay_sec[1])
        self._http.timeout.setValue(c.request_timeout_sec)
        self._http.tor_p.setValue(c.tor_probability)
        self._http.file_proxy_p.setValue(c.use_file_proxy_probability)
        self._http.follow_p.setValue(c.follow_links_probability)
        self._http.allow_ext.setChecked(c.allow_external_links)
        if c.requests_ssl_verify is True:
            self._http.ssl.setCurrentIndex(0)
        elif c.requests_ssl_verify is False:
            self._http.ssl.setCurrentIndex(1)
        else:
            self._http.ssl.setCurrentIndex(0)
        self._http.metrics_path.setText(c.metrics_output_path or "")
        self._http.worker_session.setChecked(c.requests_use_worker_session)
        self._http.requests_sticky_identity.setChecked(c.requests_sticky_client_identity)
        self._http.requests_sticky_proxy.setChecked(c.requests_sticky_proxy_per_worker)
        self._http.requests_lognormal_delays.setChecked(c.requests_lognormal_delays)
        self._http.throttle_retries.setValue(int(c.requests_throttle_max_retries))
        self._http.throttle_cap.setValue(float(c.requests_throttle_backoff_cap_sec))
        self._browser.b_delay_lo.setValue(c.browser_delay_range_sec[0])
        self._browser.b_delay_hi.setValue(c.browser_delay_range_sec[1])
        self._browser.b_init_lo.setValue(c.browser_initial_pause_range_sec[0])
        self._browser.b_init_hi.setValue(c.browser_initial_pause_range_sec[1])
        self._browser.b_sess_lo.setValue(c.browser_session_floor_sec)
        self._browser.b_sess_hi.setValue(c.browser_session_cap_sec)
        self._browser.headless.setChecked(c.headless)
        self._browser.humanize.setChecked(c.humanize_behavior)
        self._browser.rotate_fp.setChecked(c.rotate_fingerprint)
        self._browser.block_tr.setChecked(c.block_trackers)
        self._browser.disable_web_security.setChecked(c.browser_disable_web_security)
        self._browser.b_tor.setChecked(c.use_tor)
        self._browser.chrome_ver.setText(
            "" if c.chrome_version_main is None else str(c.chrome_version_main)
        )
        self._browser.chromedriver_path.setText(c.chrome_driver_executable_path or "")
        self._browser.chrome_browser_path.setText(c.chrome_browser_executable_path or "")
        self._browser.browser_start_url.setText(c.browser_start_url or "")
        self._browser.read_lo.setValue(c.browser_reading_time_sec[0])
        self._browser.read_hi.setValue(c.browser_reading_time_sec[1])
        self._browser.scroll_style.setCurrentText(c.browser_scroll_style)
        self._browser.lat_ms_lo.setValue(c.browser_extra_latency_ms[0])
        self._browser.lat_ms_hi.setValue(c.browser_extra_latency_ms[1])
        self._browser.timing_jitter.setValue(c.browser_timing_jitter_sec)
        self._browser.user_data_dir.setText(c.browser_user_data_dir or "")
        self._browser.user_data_parent.setText(c.browser_user_data_parent_dir or "")
        self._browser.ref_p.setValue(c.browser_referrer_probability)
        self._browser.internal_links_only.setChecked(c.browser_internal_links_only)
        self._browser.mobile_ua_p.setValue(c.browser_mobile_ua_probability)
        self._browser.canvas_noise.setChecked(c.browser_canvas_noise)
        self._browser.allow_double.setChecked(c.browser_allow_double_click)
        self._browser.allow_right.setChecked(c.browser_allow_right_click)
        self._browser.allow_form.setChecked(c.browser_allow_form_interaction)
        self._browser.allow_media.setChecked(c.browser_allow_media_interaction)
        self._browser.dispatch_dom.setChecked(c.browser_dispatch_dom_events)

    def _on_load_preset(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Load preset", "", "JSON (*.json);;All (*)"
        )
        if not path:
            return
        try:
            cfg = load_preset_path(path)
        except (OSError, ValueError, TypeError) as e:
            QMessageBox.warning(self, "Preset", str(e))
            return
        self._preset_base = cfg
        self._apply_preset_to_ui(cfg)
        self._append_log(f"— Loaded preset: {path} —")

    def _on_save_preset(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save preset",
            "sendtraffic-preset.json",
            "JSON (*.json);;All (*)",
        )
        if not path:
            return
        try:
            save_preset_path(path, self._build_config())
        except OSError as e:
            QMessageBox.warning(self, "Preset", str(e))
            return
        self._append_log(f"— Saved preset: {path} —")

    def _build_config(self) -> Config:
        base = self._preset_base or Config()
        transport = cast(
            Literal["requests", "browser"],
            self._common.transport.currentText(),
        )
        ssl_verify: bool | str = self._http.ssl.currentIndex() == 0
        if self._http.ssl.currentIndex() == 1:
            ssl_verify = False

        chrome_ver: int | None = None
        text = self._browser.chrome_ver.text().strip()
        if text.isdigit():
            chrome_ver = int(text)

        cd_path = self._browser.chromedriver_path.text().strip() or None
        chrome_exe = self._browser.chrome_browser_path.text().strip() or None

        match_total = self._common.match_proxy_total.isChecked()
        metrics_raw = self._http.metrics_path.text().strip()
        return replace(
            base,
            transport=transport,
            target_url=self._common.target_url.text().strip() or "https://example.com",
            threads=self._common.threads.value(),
            requests_per_thread=self._common.per_thread.value(),
            delay_range_sec=(self._http.delay_lo.value(), self._http.delay_hi.value()),
            pre_request_delay_sec=(self._http.pre_lo.value(), self._http.pre_hi.value()),
            request_timeout_sec=self._http.timeout.value(),
            proxy_list_path=self._common.proxy_path.text().strip() or "proxies.txt",
            user_agents_path=self._common.ua_path.text().strip() or "user_agents.json",
            validate_proxies_on_load=self._common.validate_proxies.isChecked(),
            proxy_check_url=self._common.proxy_check_url.text().strip()
            or "https://httpbin.org/ip",
            proxy_check_timeout_sec=float(self._common.proxy_check_timeout.value()),
            total_requests_match_proxy_count=match_total,
            tor_probability=self._http.tor_p.value(),
            use_file_proxy_probability=self._http.file_proxy_p.value(),
            follow_links_probability=(
                0.0 if match_total else self._http.follow_p.value()
            ),
            allow_external_links=self._http.allow_ext.isChecked(),
            requests_ssl_verify=ssl_verify,
            requests_use_worker_session=self._http.worker_session.isChecked(),
            requests_sticky_client_identity=self._http.requests_sticky_identity.isChecked(),
            requests_sticky_proxy_per_worker=self._http.requests_sticky_proxy.isChecked(),
            requests_lognormal_delays=self._http.requests_lognormal_delays.isChecked(),
            requests_throttle_max_retries=self._http.throttle_retries.value(),
            requests_throttle_backoff_cap_sec=float(self._http.throttle_cap.value()),
            headless=self._browser.headless.isChecked(),
            humanize_behavior=self._browser.humanize.isChecked(),
            rotate_fingerprint=self._browser.rotate_fp.isChecked(),
            block_trackers=self._browser.block_tr.isChecked(),
            browser_disable_web_security=self._browser.disable_web_security.isChecked(),
            use_tor=self._browser.b_tor.isChecked(),
            browser_delay_range_sec=(
                self._browser.b_delay_lo.value(),
                self._browser.b_delay_hi.value(),
            ),
            browser_initial_pause_range_sec=(
                self._browser.b_init_lo.value(),
                self._browser.b_init_hi.value(),
            ),
            browser_session_floor_sec=self._browser.b_sess_lo.value(),
            browser_session_cap_sec=max(
                self._browser.b_sess_lo.value(), self._browser.b_sess_hi.value()
            ),
            chrome_version_main=chrome_ver,
            chrome_driver_executable_path=cd_path,
            chrome_browser_executable_path=chrome_exe,
            metrics_output_path=metrics_raw if metrics_raw else None,
            browser_start_url=self._browser.browser_start_url.text().strip(),
            browser_reading_time_sec=(
                self._browser.read_lo.value(),
                self._browser.read_hi.value(),
            ),
            browser_scroll_style=cast(
                Literal["profile", "percentiles"],
                self._browser.scroll_style.currentText(),
            ),
            browser_extra_latency_ms=(
                self._browser.lat_ms_lo.value(),
                self._browser.lat_ms_hi.value(),
            ),
            browser_timing_jitter_sec=float(self._browser.timing_jitter.value()),
            browser_user_data_dir=(
                (t := self._browser.user_data_dir.text().strip()) and t or None
            ),
            browser_user_data_parent_dir=(
                (u := self._browser.user_data_parent.text().strip()) and u or None
            ),
            browser_referrer_probability=float(self._browser.ref_p.value()),
            browser_internal_links_only=self._browser.internal_links_only.isChecked(),
            browser_mobile_ua_probability=float(self._browser.mobile_ua_p.value()),
            browser_canvas_noise=self._browser.canvas_noise.isChecked(),
            browser_allow_double_click=self._browser.allow_double.isChecked(),
            browser_allow_right_click=self._browser.allow_right.isChecked(),
            browser_allow_form_interaction=self._browser.allow_form.isChecked(),
            browser_allow_media_interaction=self._browser.allow_media.isChecked(),
            browser_dispatch_dom_events=self._browser.dispatch_dom.isChecked(),
        )

    def _browse_chromedriver(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "chromedriver", "", "Executable (chromedriver*);;All (*)"
        )
        if path:
            self._browser.chromedriver_path.setText(path)

    def _browse_chrome_browser(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Chrome or Chromium",
            "",
            "Chrome (chrome.exe);;All (*)",
        )
        if path:
            self._browser.chrome_browser_path.setText(path)

    def _browse_browser_user_data_dir(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Chrome user data directory")
        if d:
            self._browser.user_data_dir.setText(d)

    def _browse_browser_user_data_parent(self) -> None:
        d = QFileDialog.getExistingDirectory(
            self, "Parent folder for ephemeral Chrome profiles"
        )
        if d:
            self._browser.user_data_parent.setText(d)

    @Slot(str)
    def _append_log(self, line: str) -> None:
        self._log.appendPlainText(line)

    def _on_start(self) -> None:
        if self._validate_worker and self._validate_worker.isRunning():
            QMessageBox.warning(
                self, "Busy", "Wait for proxy validation to finish, or press Stop."
            )
            return
        if self._overview_worker and self._overview_worker.isRunning():
            QMessageBox.warning(
                self, "Busy", "Wait for proxy overview scan to finish, or press Stop."
            )
            return
        if self._worker and self._worker.isRunning():
            return
        try:
            cfg = self._build_config()
        except Exception as e:
            QMessageBox.warning(self, "Config", str(e))
            return

        if cfg.transport == "browser":
            self._generator = BrowserTrafficGenerator(cfg)
        else:
            self._generator = TrafficGenerator(cfg)
        self._generator.reset_cancel()

        if cfg.total_requests_match_proxy_count:
            if cfg.transport == "browser" and cfg.use_tor:
                QMessageBox.warning(
                    self,
                    "Config",
                    "Proxy-count mode needs proxies from your file. "
                    "Turn off “Browser: use Tor SOCKS” or disable "
                    "“Total requests = number of proxies”.",
                )
                return
            if isinstance(self._generator, TrafficGenerator):
                n_proxies = len(self._generator.proxies)
            else:
                n_proxies = len(self._generator._proxy_urls)
            if n_proxies == 0:
                QMessageBox.warning(
                    self,
                    "Config",
                    "Proxy-count mode needs at least one proxy in the list file.",
                )
                return

        self._worker = LoadTestThread(cfg, self._generator, self)
        self._worker.finished.connect(self._on_worker_finished)
        self._worker.failed.connect(self._on_worker_failed)

        self._append_log("— Starting —")
        self._worker.start()
        self._refresh_secondary_buttons()

    def _on_stop(self) -> None:
        if self._validate_worker and self._validate_worker.isRunning():
            self._validate_worker.request_cancel()
            self._append_log("— Validate cancel requested —")
            return
        if self._overview_worker and self._overview_worker.isRunning():
            self._overview_worker.request_cancel()
            self._append_log("— Overview scan cancel requested —")
            return
        if self._generator is not None:
            self._generator.cancel()
            self._append_log("— Stop requested (workers finish current unit) —")

    @Slot()
    def _on_worker_finished(self) -> None:
        self._refresh_secondary_buttons()
        self._append_log("— Finished —")

    @Slot(str)
    def _on_worker_failed(self, tb: str) -> None:
        self._append_log(tb)
        self._on_worker_finished()


def run_app() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("sendtraffic")
    w = MainWindow()
    w.show()
    return app.exec()
