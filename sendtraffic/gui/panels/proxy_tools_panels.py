"""Validate and overview proxy tool tabs."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)


class ValidateProxiesPanel(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        outer = QVBoxLayout(self)

        gb_val = QGroupBox("Validate proxy list file")
        form = QFormLayout(gb_val)

        row_f = QHBoxLayout()
        self.file_path = QLineEdit("proxies.txt")
        self.btn_browse = QPushButton("Browse…")
        row_f.addWidget(self.file_path)
        row_f.addWidget(self.btn_browse)
        wf = QWidget()
        wf.setLayout(row_f)
        form.addRow("Proxy list file", wf)

        self.check_url = QLineEdit()
        self.check_url.setPlaceholderText("empty = Config default (httpbin ip)")
        form.addRow("Check URL", self.check_url)

        self.check_timeout = QDoubleSpinBox()
        self.check_timeout.setRange(0, 120)
        self.check_timeout.setDecimals(1)
        self.check_timeout.setValue(0)
        self.check_timeout.setSpecialValueText("default")
        form.addRow("Check timeout (s)", self.check_timeout)

        self.workers = QSpinBox()
        self.workers.setRange(1, 128)
        self.workers.setValue(32)
        form.addRow("Parallel workers", self.workers)

        self.backup = QCheckBox("Create .bak backup before rewriting file")
        self.backup.setChecked(True)
        form.addRow(self.backup)

        hint = QLabel(
            "Blank lines and # comments are skipped during checks. "
            "If you remove failures, the file is rewritten with one working proxy per line only."
        )
        hint.setWordWrap(True)
        form.addRow(hint)

        self.btn_run = QPushButton("Run validation")
        form.addRow(self.btn_run)

        outer.addWidget(gb_val)
        outer.addStretch()


class ProxyOverviewPanel(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)

        top = QGroupBox("Scan all proxies (summary)")
        form = QFormLayout(top)

        row_f = QHBoxLayout()
        self.file_path = QLineEdit("proxies.txt")
        self.btn_browse = QPushButton("Browse…")
        row_f.addWidget(self.file_path)
        row_f.addWidget(self.btn_browse)
        wf = QWidget()
        wf.setLayout(row_f)
        form.addRow("Proxy list file", wf)

        row_r = QHBoxLayout()
        self.btn_reload = QPushButton("Reload list")
        self.btn_reload.setToolTip("Re-read lines from the file (for row count).")
        row_r.addWidget(self.btn_reload)
        row_r.addStretch()
        wr = QWidget()
        wr.setLayout(row_r)
        form.addRow("", wr)

        self.workers = QSpinBox()
        self.workers.setRange(1, 32)
        self.workers.setValue(4)
        form.addRow("Parallel workers", self.workers)

        self.timeout = QDoubleSpinBox()
        self.timeout.setRange(0, 120)
        self.timeout.setDecimals(1)
        self.timeout.setValue(0)
        self.timeout.setSpecialValueText("default (12s)")
        form.addRow("Request timeout (s)", self.timeout)

        self.geo_host = QCheckBox("Geolocate proxy hostname (DNS → country / city / ISP)")
        self.geo_host.setChecked(True)
        form.addRow(self.geo_host)

        self.geo_exit = QCheckBox("Geolocate exit IP (what sites see through this proxy)")
        self.geo_exit.setChecked(True)
        form.addRow(self.geo_exit)

        oh = QLabel(
            "Scans every line in the file (one row per proxy): exit IP and optional geo. "
            "Large lists can take a while — use Stop to cancel."
        )
        oh.setWordWrap(True)
        form.addRow(oh)

        self.btn_scan = QPushButton("Scan all proxies")
        form.addRow(self.btn_scan)

        layout.addWidget(top)

        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(
            [
                "Proxy",
                "Status",
                "Exit IP",
                "Country",
                "City",
                "Latency (ms)",
                "ISP",
                "Notes",
            ]
        )
        ohh = self.table.horizontalHeader()
        ohh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for c in range(1, 8):
            ohh.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setWordWrap(True)
        self.table.setMinimumHeight(320)
        self.table.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        layout.addWidget(self.table, stretch=1)
