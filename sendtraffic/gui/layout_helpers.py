"""Shared Qt layout helpers for tab panels."""

from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QLabel, QScrollArea, QWidget


def pair_widgets(a: QWidget, b: QWidget) -> QWidget:
    row = QHBoxLayout()
    row.addWidget(a)
    row.addWidget(QLabel("—"))
    row.addWidget(b)
    w = QWidget()
    w.setLayout(row)
    return w


def wrap_scroll(inner: QWidget) -> QScrollArea:
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setWidget(inner)
    return scroll
