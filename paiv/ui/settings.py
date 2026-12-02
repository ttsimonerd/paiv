"""A small settings card opened from the tray, never a taskbar window."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QCheckBox,
    QComboBox,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..config import Config
from ..hotkey import HotkeyError, normalize_shortcut

MONITORS = (
    ("cursor", "Screen under the cursor"),
    ("primary", "Primary screen"),
    ("all", "All screens"),
)


class ChevronComboBox(QComboBox):
    """A combo box with a visible chevron on the dark settings card."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._chevron = QLabel("▾", self)
        self._chevron.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._chevron.setStyleSheet("color: #9aa4b8; background: transparent;")
        self._chevron.setFixedWidth(14)
        self._chevron.setAlignment(Qt.AlignmentFlag.AlignCenter)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._chevron.adjustSize()
        self._chevron.move(
            self.width() - self._chevron.width() - 8,
            (self.height() - self._chevron.height()) // 2,
        )
        self._chevron.raise_()


class SettingsWindow(QWidget):
    saved = Signal(dict)

    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowTitle("paiv settings")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedWidth(470)
        self._build()
        self._escape = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        self._escape.activated.connect(self.hide)

    def _build(self) -> None:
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
        title = QLabel("Settings", card)
        title.setObjectName("title")
        close = QPushButton("✕", card)
        close.setObjectName("close")
        close.setFixedSize(24, 24)
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.clicked.connect(self.hide)
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(close)
        layout.addLayout(header)

        layout.addWidget(self._label("MODEL"))
        self._model = ChevronComboBox(card)
        self._model.setEditable(True)
        self._model.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        layout.addWidget(self._model)

        layout.addWidget(self._label("HOTKEY"))
        self._hotkey = QLineEdit(card)
        self._hotkey.setObjectName("setting")
        self._hotkey.setPlaceholderText("ctrl+alt+space")
        layout.addWidget(self._hotkey)

        layout.addWidget(self._label("CAPTURE"))
        self._monitor = ChevronComboBox(card)
        for value, label in MONITORS:
            self._monitor.addItem(label, value)
        layout.addWidget(self._monitor)

        layout.addWidget(self._label("CONTEXT BUDGET"))
        budget = QHBoxLayout()
        budget.setSpacing(12)
        followups = QVBoxLayout()
        followups.setSpacing(4)
        followups.addWidget(self._label("FOLLOW-UPS"))
        self._max_followups = self._spin(card, 1, 50, " turns")
        self._max_followups.setFixedWidth(92)
        followups.addWidget(self._max_followups)
        chars = QVBoxLayout()
        chars.setSpacing(4)
        chars.addWidget(self._label("TEXT TOKENS (EST.)"))
        self._max_tokens = self._spin(card, 250, 50_000, " tok", step=100)
        self._max_tokens.setToolTip(
            "Estimated from prompt text at about 4 characters per token"
        )
        chars.addWidget(self._max_tokens)
        budget.addLayout(followups)
        budget.addLayout(chars, 1)
        layout.addLayout(budget)
        budget_hint = QLabel(
            "Either limit ends the conversation; Clear or Select area starts a new one.",
            card,
        )
        budget_hint.setObjectName("hint")
        budget_hint.setWordWrap(True)
        layout.addWidget(budget_hint)

        self._autostart = QCheckBox("Start paiv at login", card)
        layout.addWidget(self._autostart)

        self._status = QLabel("", card)
        self._status.setObjectName("status")
        self._status.setWordWrap(True)
        layout.addWidget(self._status)

        buttons = QHBoxLayout()
        cancel = QPushButton("Cancel", card)
        cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel.clicked.connect(self.hide)
        self._save = QPushButton("Save", card)
        self._save.setObjectName("primary")
        self._save.setCursor(Qt.CursorShape.PointingHandCursor)
        self._save.clicked.connect(self._submit)
        buttons.addStretch(1)
        buttons.addWidget(cancel)
        buttons.addWidget(self._save)
        layout.addLayout(buttons)

    @staticmethod
    def _label(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("section")
        return label

    @staticmethod
    def _spin(
        card: QWidget, low: int, high: int, suffix: str, *, step: int = 1
    ) -> QSpinBox:
        spin = QSpinBox(card)
        spin.setRange(low, high)
        spin.setSingleStep(step)
        spin.setSuffix(suffix)
        spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        spin.setAlignment(Qt.AlignmentFlag.AlignRight)
        return spin

    def open_for(self, cfg: Config, models: list[str], autostart_enabled: bool) -> None:
        self._model.clear()
        for name in models:
            self._model.addItem(name)
        index = self._model.findText(cfg.model)
        if index < 0:
            self._model.addItem(cfg.model)
            index = self._model.count() - 1
        self._model.setCurrentIndex(index)
        self._hotkey.setText(cfg.hotkey)
        monitor_index = self._monitor.findData(cfg.capture.monitor)
        self._monitor.setCurrentIndex(max(0, monitor_index))
        self._autostart.setChecked(autostart_enabled)
        self._max_followups.setValue(cfg.context.max_followups)
        self._max_tokens.setValue(cfg.context.max_tokens)
        self._set_status(
            "Changes apply immediately. Changing the model drops the current follow-up.",
            "info",
        )
        self._save.setEnabled(True)
        self.adjustSize()
        self._position()
        self.show()
        self.raise_()
        self.activateWindow()
        handle = self.windowHandle()
        if handle is not None:
            handle.requestActivate()
        self._hotkey.setFocus(Qt.FocusReason.OtherFocusReason)
        self._hotkey.selectAll()

    def apply_result(self, ok: bool, message: str) -> None:
        self._save.setEnabled(True)
        self._set_status(message, "ok" if ok else "error")
        if ok:
            self.hide()

    def _submit(self) -> None:
        try:
            canonical = normalize_shortcut(self._hotkey.text())
        except HotkeyError as exc:
            self._set_status(str(exc), "error")
            return
        model = self._model.currentText().strip()
        if not model:
            self._set_status("Choose a model.", "error")
            return
        monitor = self._monitor.currentData()
        self._save.setEnabled(False)
        self._set_status("Saving…", "info")
        self.saved.emit(
            {
                "model": model,
                "hotkey": canonical,
                "monitor": monitor,
                "max_followups": self._max_followups.value(),
                "max_tokens": self._max_tokens.value(),
                "autostart": self._autostart.isChecked(),
            }
        )

    def _set_status(self, text: str, kind: str) -> None:
        self._status.setText(text)
        self._status.setProperty("state", kind)
        style = self._status.style()
        style.unpolish(self._status)
        style.polish(self._status)

    def _position(self) -> None:
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        if screen is None:
            return
        geometry = screen.availableGeometry()
        x = geometry.left() + max(0, (geometry.width() - self.width()) // 2)
        y = geometry.top() + int(geometry.height() * 0.2)
        self.move(x, y)

    def closeEvent(self, event) -> None:
        event.ignore()
        self.hide()
