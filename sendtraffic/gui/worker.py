"""Background thread for load test (blocking work off the GUI thread)."""

from __future__ import annotations

import logging
import traceback
from typing import Any

from PySide6.QtCore import QThread, Signal

from sendtraffic.config import Config
from sendtraffic.runner import run_load_test


class LoadTestThread(QThread):
    """Runs ``run_load_test`` with a pre-built generator (for cancel support)."""

    failed = Signal(str)

    def __init__(self, config: Config, generator: Any, parent=None) -> None:
        super().__init__(parent)
        self._config = config
        self._generator = generator

    def run(self) -> None:
        try:
            run_load_test(self._config, self._generator)
        except Exception:
            logging.exception("Load test crashed")
            self.failed.emit(traceback.format_exc())
