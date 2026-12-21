"""Shared UI components. A button/card/field is defined ONCE here and configured by properties."""
from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDoubleSpinBox, QFormLayout, QFrame, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton,
                               QVBoxLayout, QWidget)

from . import theme


def make_button(text: str, on_click: Optional[Callable[[], None]] = None, kind: str = "normal", tooltip: str = "") -> QPushButton:
    """kind: normal | primary | danger. The only button factory in the application."""
    b = QPushButton(text)
    b.setProperty("kind", kind)
    b.setCursor(Qt.PointingHandCursor)
    if tooltip:
        b.setToolTip(tooltip)
    if on_click:
        b.clicked.connect(lambda _=False: on_click())
    return b


def make_label(text: str, role: str = "") -> QLabel:
    lab = QLabel(text)
    if role:
        lab.setObjectName(role)       # title | section | muted
    lab.setWordWrap(True)
    return lab


class Card(QFrame):
    def __init__(self, title: str = "", parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("card")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(theme.SPACING + 4, theme.SPACING + 2, theme.SPACING + 4, theme.SPACING + 4)
        self.body.setSpacing(theme.SPACING)
        if title:
            self.body.addWidget(make_label(title, "section"))

    def add(self, w: QWidget) -> QWidget:
        self.body.addWidget(w)
        return w

    def add_layout(self, lay) -> None:
        self.body.addLayout(lay)


class StatusPill(QLabel):
    def set_state(self, text: str, level: str = "muted") -> None:
        color = {"ok": theme.PALETTE["ok"], "warn": theme.PALETTE["warn"], "danger": theme.PALETTE["danger"]}.get(level, theme.PALETTE["muted"])
        self.setText(f"  ●  {text}  ")
        self.setStyleSheet(f"color:{color}; border:1px solid {color}; border-radius:10px; padding:2px 6px;")


def spin(value: float = 0.0, lo: float = -1e6, hi: float = 1e6, decimals: int = 3, suffix: str = "", step: float = 1.0) -> QDoubleSpinBox:
    s = QDoubleSpinBox()
    s.setRange(lo, hi); s.setDecimals(decimals); s.setSingleStep(step); s.setValue(value)
    if suffix:
        s.setSuffix(f" {suffix}")
    s.setGroupSeparatorShown(False)
    s.setKeyboardTracking(False)
    return s


def form(rows: list[tuple[str, QWidget]]) -> QFormLayout:
    f = QFormLayout()
    f.setLabelAlignment(Qt.AlignLeft)
    f.setHorizontalSpacing(theme.SPACING * 2)
    for label, w in rows:
        f.addRow(label, w)
    return f


class LogView(QPlainTextEdit):
    def __init__(self, max_lines: int = 3000):
        super().__init__()
        self.setReadOnly(True)
        self.setMaximumBlockCount(max_lines)
        self.setStyleSheet(f"font-family: Consolas, 'Cascadia Mono', monospace; font-size: 9.5pt;")

    def log(self, text: str) -> None:
        self.appendPlainText(text)


def page_scaffold(title: str, subtitle: str = "") -> tuple[QWidget, QVBoxLayout]:
    w = QWidget(); w.setObjectName("page")
    lay = QVBoxLayout(w)
    lay.setContentsMargins(24, 20, 24, 20); lay.setSpacing(theme.SPACING + 2)
    lay.addWidget(make_label(title, "title"))
    if subtitle:
        lay.addWidget(make_label(subtitle, "muted"))
    return w, lay


def hbox(*widgets: QWidget, stretch_last: bool = False) -> QHBoxLayout:
    h = QHBoxLayout(); h.setSpacing(theme.SPACING)
    for w in widgets:
        h.addWidget(w)
    if stretch_last:
        h.addStretch(1)
    return h
