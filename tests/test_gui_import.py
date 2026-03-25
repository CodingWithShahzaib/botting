"""GUI is optional; skip if PySide6 is not installed."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")


def test_gui_modules_import() -> None:
    from sendtraffic.gui.logging_bridge import LogEmitter, QtLogHandler
    from sendtraffic.gui.worker import LoadTestThread
    from sendtraffic.gui import main_window as mw

    assert LogEmitter is not None
    assert QtLogHandler is not None
    assert LoadTestThread is not None
    assert mw.run_app is not None
