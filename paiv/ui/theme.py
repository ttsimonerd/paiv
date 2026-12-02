"""Dark, high-contrast overlay styling."""

from __future__ import annotations

STYLESHEET = """
QWidget {
    color: #e7ebf3;
    font-family: "Inter", "Segoe UI", "Ubuntu", "Noto Sans", sans-serif;
    font-size: 13px;
}

QFrame#card {
    background-color: #1a1d24;
    border: 1px solid #2e3440;
    border-radius: 16px;
}

QLabel#title {
    color: #f2f5fb;
    font-size: 15px;
    font-weight: 600;
    letter-spacing: 0.5px;
}

QLabel#hint {
    color: #8a93a6;
    font-size: 11px;
}

QLabel#status {
    color: #9aa4b8;
    font-size: 12px;
}

QLabel#status[state="error"] {
    color: #ff9d9d;
}

QLabel#status[state="ok"] {
    color: #8fd3a8;
}

QLabel#counter {
    color: #9aa4b8;
    font-size: 11px;
    padding: 2px 6px;
    border: 1px solid transparent;
    border-radius: 6px;
}

QLabel#counter[state="low"] {
    color: #ffbe7a;
    background-color: #2a2116;
    border-color: #5a4628;
}

QLabel#region {
    color: #8fa8ff;
    font-size: 11px;
}

QLabel#coachBadge {
    background-color: #243052;
    color: #aebfff;
    border-radius: 11px;
    font-size: 11px;
    font-weight: 600;
}

QLabel#coachHeading {
    color: #e7ebf3;
    font-size: 12px;
    font-weight: 600;
}

QLabel#coachBody {
    color: #9aa4b8;
    font-size: 12px;
}

QPushButton#chip {
    background-color: #202632;
    border: 1px solid #303849;
    border-radius: 999px;
    padding: 4px 10px;
    color: #aeb8cc;
    font-size: 11px;
}

QPushButton#chip:hover {
    background-color: #2b3342;
    color: #e0e6f2;
}

QPushButton#chip:disabled {
    color: #5e6779;
    border-color: #272d39;
}

QComboBox, QLineEdit#setting {
    background-color: #101319;
    border: 1px solid #333b4b;
    border-radius: 8px;
    padding: 6px 28px 6px 9px;
    color: #f1f4fa;
}

QSpinBox {
    background-color: #101319;
    border: 1px solid #333b4b;
    border-radius: 8px;
    padding: 6px 9px;
    color: #f1f4fa;
}

QComboBox:focus, QLineEdit#setting:focus, QSpinBox:focus {
    border-color: #6d8bfb;
}

QComboBox::drop-down {
    border: none;
    width: 18px;
}

QComboBox QAbstractItemView {
    background-color: #1a1f28;
    color: #e7ebf3;
    border: 1px solid #333b4b;
    selection-background-color: #31405f;
}

QCheckBox {
    color: #cfd6e4;
    spacing: 8px;
}

QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid #3a4355;
    background: #101319;
}

QCheckBox::indicator:checked {
    background: #5c7bf7;
    border-color: #5c7bf7;
}

QLabel#section {
    color: #8a93a6;
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.4px;
}

QLineEdit#prompt {
    background-color: #101319;
    border: 1px solid #333b4b;
    border-radius: 10px;
    padding: 9px 12px;
    color: #f1f4fa;
    selection-background-color: #4666d6;
}

QLineEdit#prompt:focus {
    border-color: #6d8bfb;
}

QLineEdit#prompt:read-only {
    color: #aeb6c7;
}

QTextBrowser#answer {
    background: transparent;
    border: none;
    color: #dde3ee;
    font-size: 14px;
    selection-background-color: #4666d6;
}

QPushButton {
    background-color: #262c38;
    border: 1px solid #343d4e;
    border-radius: 8px;
    padding: 7px 14px;
    color: #dde3ee;
}

QPushButton:hover {
    background-color: #2f3745;
}

QPushButton:pressed {
    background-color: #232936;
}

QPushButton:disabled {
    background-color: #22262f;
    border-color: #2a303c;
    color: #6d7586;
}

QPushButton#primary {
    background-color: #5c7bf7;
    border: none;
    color: #0b1020;
    font-weight: 600;
    padding: 8px 18px;
}

QPushButton#primary:hover {
    background-color: #7290ff;
}

QPushButton#primary:disabled {
    background-color: #303a55;
    color: #7c86a2;
}

QPushButton#close {
    background: transparent;
    border: none;
    color: #7f8899;
    font-size: 14px;
    padding: 0;
}

QPushButton#close:hover {
    color: #ff9d9d;
    background: transparent;
}

QScrollBar:vertical {
    background: transparent;
    width: 8px;
    margin: 2px 0;
}

QScrollBar::handle:vertical {
    background: #394152;
    border-radius: 4px;
    min-height: 24px;
}

QScrollBar::handle:vertical:hover {
    background: #4a5468;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: transparent;
    height: 0;
}
"""


def apply_theme(app) -> None:
    app.setStyle("Fusion")
    app.setStyleSheet(STYLESHEET)
