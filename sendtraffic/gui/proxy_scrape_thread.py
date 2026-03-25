"""Background threads for proxy validate/overview in the GUI."""

from __future__ import annotations

import logging
import threading
import traceback
from PySide6.QtCore import QThread, Signal

from sendtraffic.proxy_overview import batch_inspect_proxy_lines
from sendtraffic.proxy_scrape_jobs import ValidateProxyFileJobParams, run_validate_proxy_file_job


class ProxyValidateThread(QThread):
    """Background thread: probe each line in a proxy file."""

    finished_ok = Signal(object)
    failed = Signal(str)

    def __init__(
        self,
        params: ValidateProxyFileJobParams,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._params = params
        self._cancel = threading.Event()

    def request_cancel(self) -> None:
        self._cancel.set()

    def run(self) -> None:
        log = logging.getLogger("sendtraffic.proxy_validate")
        try:
            path, valid, invalid, skipped = run_validate_proxy_file_job(
                self._params, log=log, cancel_event=self._cancel
            )
            self.finished_ok.emit(
                {
                    "path": path,
                    "valid": valid,
                    "invalid": invalid,
                    "skipped": skipped,
                }
            )
        except Exception:
            logging.exception("Proxy validate failed")
            self.failed.emit(traceback.format_exc())


class ProxyOverviewThread(QThread):
    """Background: inspect all lines in a list (compact table rows)."""

    finished_ok = Signal(object)
    failed = Signal(str)
    progress_line = Signal(str)

    def __init__(
        self,
        lines: list[str],
        timeout: float,
        requests_ssl_verify: bool,
        lookup_host_geo: bool,
        lookup_exit_geo: bool,
        workers: int,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._lines = lines
        self._timeout = timeout
        self._verify = requests_ssl_verify
        self._lookup_host_geo = lookup_host_geo
        self._lookup_exit_geo = lookup_exit_geo
        self._workers = workers
        self._cancel = threading.Event()

    def request_cancel(self) -> None:
        self._cancel.set()

    def run(self) -> None:
        try:
            def prog(msg: str) -> None:
                self.progress_line.emit(msg)

            rows = batch_inspect_proxy_lines(
                self._lines,
                timeout=self._timeout,
                verify_ssl=self._verify,
                lookup_host_geo=self._lookup_host_geo,
                lookup_exit_geo=self._lookup_exit_geo,
                max_workers=max(1, self._workers),
                progress=prog,
                cancel_event=self._cancel,
            )
            self.finished_ok.emit(rows)
        except Exception:
            logging.exception("Proxy overview failed")
            self.failed.emit(traceback.format_exc())
