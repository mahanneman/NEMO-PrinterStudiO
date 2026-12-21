"""Design system tokens + one stylesheet. Every colour/size used by the GUI comes from here."""
from __future__ import annotations

PALETTE = {
    "bg": "#14161a", "panel": "#1c1f26", "card": "#232731", "border": "#30343f", "text": "#e6e8ee",
    "muted": "#98a0b3", "accent": "#3b82f6", "accent_hover": "#5b9bff", "ok": "#22c55e", "warn": "#f59e0b",
    "danger": "#ef4444", "danger_hover": "#ff6b6b", "input": "#191c23",
}
LAYER_COLORS = {"print": "#4ade80", "travel": "#64748b", "retract": "#f59e0b", "bed": "#2a2f3b", "limit": "#3b82f6"}
FONT_FAMILY = '"Segoe UI", "Inter", "Noto Sans", sans-serif'
RADIUS, SPACING = 8, 12


def stylesheet() -> str:
    p = PALETTE
    return f"""
    * {{ font-family: {FONT_FAMILY}; font-size: 10.5pt; color: {p['text']}; }}
    QMainWindow, QWidget#page {{ background: {p['bg']}; }}
    QWidget#sidebar {{ background: {p['panel']}; border-right: 1px solid {p['border']}; }}
    QFrame#card {{ background: {p['card']}; border: 1px solid {p['border']}; border-radius: {RADIUS}px; }}
    QLabel#title {{ font-size: 17pt; font-weight: 600; }}
    QLabel#section {{ font-size: 11.5pt; font-weight: 600; color: {p['text']}; }}
    QLabel#muted {{ color: {p['muted']}; }}
    QPushButton {{ background: {p['card']}; border: 1px solid {p['border']}; border-radius: 6px; padding: 7px 14px; }}
    QPushButton:hover {{ border-color: {p['accent']}; }}
    QPushButton:disabled {{ color: {p['muted']}; background: {p['panel']}; }}
    QPushButton[kind="primary"] {{ background: {p['accent']}; border-color: {p['accent']}; color: white; font-weight: 600; }}
    QPushButton[kind="primary"]:hover {{ background: {p['accent_hover']}; }}
    QPushButton[kind="danger"] {{ background: {p['danger']}; border-color: {p['danger']}; color: white; font-weight: 700; }}
    QPushButton[kind="danger"]:hover {{ background: {p['danger_hover']}; }}
    QPushButton#nav {{ text-align: left; border: none; border-radius: 6px; padding: 10px 14px; background: transparent; }}
    QPushButton#nav:hover {{ background: {p['card']}; }}
    QPushButton#nav:checked {{ background: {p['accent']}; color: white; font-weight: 600; }}
    QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QTextEdit, QTableWidget {{
        background: {p['input']}; border: 1px solid {p['border']}; border-radius: 6px; padding: 5px; }}
    QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border-color: {p['accent']}; }}
    QComboBox QAbstractItemView {{ background: {p['card']}; selection-background-color: {p['accent']}; }}
    QTabWidget::pane {{ border: 1px solid {p['border']}; border-radius: 6px; }}
    QTabBar::tab {{ padding: 8px 16px; background: {p['panel']}; border: 1px solid {p['border']}; }}
    QTabBar::tab:selected {{ background: {p['card']}; border-bottom-color: {p['card']}; }}
    QHeaderView::section {{ background: {p['panel']}; border: none; padding: 5px; }}
    QStatusBar {{ background: {p['panel']}; }}
    QSlider::groove:horizontal {{ height: 6px; background: {p['border']}; border-radius: 3px; }}
    QSlider::handle:horizontal {{ background: {p['accent']}; width: 16px; margin: -5px 0; border-radius: 8px; }}
    QScrollBar:vertical {{ background: {p['bg']}; width: 12px; }} QScrollBar::handle:vertical {{ background: {p['border']}; border-radius: 6px; }}
    """
