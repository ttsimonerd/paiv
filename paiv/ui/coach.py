"""A small one-time card that explains where paiv lives."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..config import Config
from ..hotkey import describe_shortcut
from .icon import app_icon


class TrayCoach(QWidget):
    """First-run orientation: tray icon, hotkey, regions and settings."""

    dismissed = Signal()
    settings_requested = Signal()

    def __init__(self, cfg: Config, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._finished = False
        self.setWindowTitle("paiv welcome")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        # Do not steal focus from whatever the user was doing at login.
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFixedWidth(430)
        self._build(cfg)
        self._escape = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        self._escape.activated.connect(self._dismiss)

    def _build(self, cfg: Config) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 18, 18, 18)

        card = QFrame(self)
        card.setObjectName("card")
        shadow = QGraphicsDropShadowEffect(card)
        shadow.setBlurRadius(42)
        shadow.setOffset(0, 9)
        shadow.setColor(QColor(0, 0, 0, 180))
        card.setGraphicsEffect(shadow)
        outer.addWidget(card)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(12)

        header = QHBoxLayout()
        header.setSpacing(10)
        icon = QLabel(card)
        icon.setFixedSize(36, 36)
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon.setPixmap(app_icon().pixmap(30, 30))
        titles = QVBoxLayout()
        titles.setSpacing(2)
        title = QLabel("paiv is in your tray", card)
        title.setObjectName("title")
        subtitle = QLabel(
            "The little eye stays in the panel — there is no taskbar window.",
            card,
        )
        subtitle.setObjectName("hint")
        subtitle.setWordWrap(True)
        titles.addWidget(title)
        titles.addWidget(subtitle)
        close = QPushButton("✕", card)
        close.setObjectName("close")
        close.setFixedSize(24, 24)
        close.setToolTip("Close")
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.clicked.connect(self._dismiss)
        header.addWidget(icon)
        header.addLayout(titles, 1)
        header.addWidget(close, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(header)

        layout.addWidget(
            self._step(
                "1",
                "Tray icon",
                "Left-click to open the card. Right-click for settings, presets and region capture.",
                card,
            )
        )
        layout.addWidget(
            self._step(
                "2",
                "Hotkey",
                f"{describe_shortcut(cfg.hotkey)} opens it from any app.",
                card,
            )
        )
        layout.addWidget(
            self._step(
                "3",
                "Ask about a region",
                "Choose “Select area” in the card, or “Ask about a region…” from the tray.",
                card,
            )
        )
        layout.addWidget(
            self._step(
                "4",
                "Change things",
                "Right-click the tray icon → Settings: model, shortcut, screen and autostart.",
                card,
            )
        )

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        settings = QPushButton("Open settings", card)
        settings.setCursor(Qt.CursorShape.PointingHandCursor)
        settings.clicked.connect(self._open_settings)
        got_it = QPushButton("Got it", card)
        got_it.setObjectName("primary")
        got_it.setCursor(Qt.CursorShape.PointingHandCursor)
        got_it.clicked.connect(self._dismiss)
        buttons.addWidget(settings)
        buttons.addStretch(1)
        buttons.addWidget(got_it)
        layout.addLayout(buttons)

    @staticmethod
    def _step(badge: str, heading: str, body: str, card: QWidget) -> QWidget:
        row = QWidget(card)
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.setSpacing(10)

        number = QLabel(badge, row)
        number.setObjectName("coachBadge")
        number.setFixedSize(22, 22)
        number.setAlignment(Qt.AlignmentFlag.AlignCenter)

        texts = QVBoxLayout()
        texts.setSpacing(1)
        title = QLabel(heading, row)
        title.setObjectName("coachHeading")
        detail = QLabel(body, row)
        detail.setObjectName("coachBody")
        detail.setWordWrap(True)
        texts.addWidget(title)
        texts.addWidget(detail)

        row_layout.addWidget(number, 0, Qt.AlignmentFlag.AlignTop)
        row_layout.addLayout(texts, 1)
        return row

    def show_for(self) -> None:
        self.adjustSize()
        self._position()
        self.show()
        self.raise_()

    def _position(self) -> None:
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        if screen is None:
            return
        geometry = screen.availableGeometry()
        x = geometry.right() - self.width() - 24
        y = geometry.bottom() - self.height() - 24
        self.move(max(geometry.left() + 12, x), max(geometry.top() + 12, y))

    def _dismiss(self) -> None:
        if self._finished:
            return
        self._finished = True
        self.hide()
        self.dismissed.emit()

    def _open_settings(self) -> None:
        if self._finished:
            return
        self._finished = True
        self.hide()
        self.settings_requested.emit()

    def closeEvent(self, event) -> None:
        event.ignore()
        self._dismiss()
