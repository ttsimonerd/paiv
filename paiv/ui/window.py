"""The floating overlay window.

A frameless, always-on-top card with one instruction field and a selectable
answer area. It never stores history: hiding it (Esc, the close button, the
global hotkey, the tray) drops the current conversation. While it stays open,
follow-up questions reuse the screenshot already held in memory.
"""

from __future__ import annotations

import time

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QCursor,
    QGuiApplication,
    QKeySequence,
    QShortcut,
    QTextCursor,
)
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ..config import Config
from ..hotkey import describe_shortcut
from ..presets import PRESETS

ANSWER_HEIGHT = 96
ANSWER_MAX_HEIGHT = 360

_MARKDOWN_CSS = """
pre { background-color: #101319; color: #dbe2f0; }
code { background-color: #101319; color: #dbe2f0; }
a { color: #8fa8ff; }
h1, h2, h3, h4 { color: #f2f5fb; }
blockquote { color: #aab3c5; }
"""


class OverlayWindow(QWidget):
    submitted = Signal(str)
    cancelled = Signal()
    region_requested = Signal()
    retry_requested = Signal()
    context_cleared = Signal()

    def __init__(self, cfg: Config, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._cfg = cfg
        self._model = cfg.model
        self._busy = False
        self._started = 0.0
        self._phase = ""
        self._done_status = "Ready."
        self._answer_text = ""
        self._drag_offset = None
        self._region_text = ""
        self._context_full = False
        self._followups_left: int | None = None
        self._tokens_left: int | None = None
        self._budget_low = False

        self.setWindowTitle("paiv")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedWidth(cfg.ui.width)
        self.setWindowOpacity(cfg.ui.opacity)

        self._build()
        self._escape = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        self._escape.activated.connect(self._request_cancel)
        self._copy_shortcut = QShortcut(QKeySequence("Ctrl+Shift+C"), self)
        self._copy_shortcut.activated.connect(self._copy_answer)

    # -- construction ---------------------------------------------------

    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 18, 18, 18)

        card = QFrame(self)
        card.setObjectName("card")
        shadow = QGraphicsDropShadowEffect(card)
        shadow.setBlurRadius(46)
        shadow.setOffset(0, 10)
        shadow.setColor(QColor(0, 0, 0, 180))
        card.setGraphicsEffect(shadow)
        outer.addWidget(card)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(10)

        header = QHBoxLayout()
        header.setSpacing(8)
        title = QLabel("paiv", card)
        title.setObjectName("title")
        hint = QLabel(f"{describe_shortcut(self._cfg.hotkey)} · Esc hides", card)
        hint.setObjectName("hint")
        close = QPushButton("✕", card)
        close.setObjectName("close")
        close.setFixedSize(24, 24)
        close.setToolTip("Hide (Esc)")
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.clicked.connect(self._request_cancel)
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(hint)
        header.addWidget(close)
        layout.addLayout(header)

        self._prompt = QLineEdit(card)
        self._prompt.setObjectName("prompt")
        self._prompt.setPlaceholderText("Ask about your screen…")
        self._prompt.setClearButtonEnabled(False)
        self._prompt.returnPressed.connect(self._submit)
        prompt_row = QHBoxLayout()
        prompt_row.setSpacing(8)
        prompt_row.addWidget(self._prompt, 1)
        self._counter = QLabel("", card)
        self._counter.setObjectName("counter")
        self._counter.setToolTip(
            "Follow-ups and estimated text tokens left in this conversation"
        )
        self._counter.hide()
        prompt_row.addWidget(self._counter, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(prompt_row)

        self._region_label = QLabel("", card)
        self._region_label.setObjectName("region")
        self._region_label.hide()
        layout.addWidget(self._region_label)

        self._chips = QHBoxLayout()
        self._chips.setSpacing(6)
        self._preset_buttons: list[QPushButton] = []
        for preset in PRESETS:
            button = QPushButton(preset.label, card)
            button.setObjectName("chip")
            button.setToolTip(preset.prompt)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _checked=False, text=preset.prompt: self.fill_prompt(text))
            self._chips.addWidget(button)
            self._preset_buttons.append(button)
        self._chips.addStretch(1)
        self._region_button = QPushButton("Select area", card)
        self._region_button.setObjectName("chip")
        self._region_button.setToolTip("Capture just part of the screen")
        self._region_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._region_button.clicked.connect(self.region_requested.emit)
        self._chips.addWidget(self._region_button)
        layout.addLayout(self._chips)

        self._status = QLabel("Ready.", card)
        self._status.setObjectName("status")
        self._status.setWordWrap(True)
        layout.addWidget(self._status)

        self._answer = QTextBrowser(card)
        self._answer.setObjectName("answer")
        self._answer.setReadOnly(True)
        self._answer.setOpenExternalLinks(False)
        self._answer.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self._answer.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._answer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._answer.setMaximumHeight(ANSWER_MAX_HEIGHT)
        self._answer.document().setDefaultStyleSheet(_MARKDOWN_CSS)
        self._answer.hide()
        layout.addWidget(self._answer)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self._clear = QPushButton("Clear", card)
        self._clear.setCursor(Qt.CursorShape.PointingHandCursor)
        self._clear.clicked.connect(self._clear_context)
        self._copy = QPushButton("Copy", card)
        self._copy.setCursor(Qt.CursorShape.PointingHandCursor)
        self._copy.setToolTip("Copy the answer (Ctrl+Shift+C)")
        self._copy.setEnabled(False)
        self._copy.clicked.connect(self._copy_answer)
        self._retry = QPushButton("Retry", card)
        self._retry.setCursor(Qt.CursorShape.PointingHandCursor)
        self._retry.hide()
        self._retry.clicked.connect(self.retry_requested.emit)
        self._ask = QPushButton("Ask", card)
        self._ask.setObjectName("primary")
        self._ask.setCursor(Qt.CursorShape.PointingHandCursor)
        self._ask.setMinimumWidth(76)
        self._ask.clicked.connect(self._submit)
        buttons.addWidget(self._clear)
        buttons.addWidget(self._copy)
        buttons.addWidget(self._retry)
        buttons.addStretch(1)
        buttons.addWidget(self._ask)
        layout.addLayout(buttons)

        self._elapsed = QTimer(self)
        self._elapsed.setInterval(1000)
        self._elapsed.timeout.connect(self._tick)
        self._copy_timer = QTimer(self)
        self._copy_timer.setSingleShot(True)
        self._copy_timer.timeout.connect(self._restore_status)

        self.reset()

    # -- public states --------------------------------------------------

    def reset(self) -> None:
        """Clear the question, answer and region; ready for a new one."""
        self._busy = False
        self._started = 0.0
        self._phase = ""
        self._answer_text = ""
        self._region_text = ""
        self._context_full = False
        self._followups_left = None
        self._tokens_left = None
        self._budget_low = False
        self._done_status = "Ready — ask anything about this screen."
        self._prompt.clear()
        self._prompt.setReadOnly(False)
        self._prompt.setEnabled(True)
        self._prompt.setPlaceholderText("Ask about your screen…")
        self._region_label.clear()
        self._region_label.hide()
        self._answer.clear()
        self._answer.setMinimumHeight(0)
        self._answer.hide()
        self._retry.hide()
        self._set_busy(False)
        self._copy.setEnabled(False)
        self._elapsed.stop()
        self._copy_timer.stop()
        self._set_status(self._done_status, "info")

    def show_waiting(self, model: str | None = None, prompt: str = "") -> None:
        if model:
            self._model = model
        self.reset()
        if prompt:
            self._prompt.setText(prompt)
            self._prompt.selectAll()
        self.adjustSize()
        self._position()
        self.show()
        self.raise_()
        self._activate()
        self._prompt.setFocus(Qt.FocusReason.OtherFocusReason)

    def prepare_question(self, prompt: str) -> None:
        """The first turn: called just before the window hides for capture."""
        self._context_full = False
        self._followups_left = None
        self._tokens_left = None
        self._budget_low = False
        self._prompt.setText(prompt)
        self._prompt.setReadOnly(True)
        self._busy = True
        self._started = time.monotonic()
        self._phase = "Capturing your screen"
        self._answer_text = ""
        self._answer.clear()
        self._answer.setMinimumHeight(0)
        self._answer.hide()
        self._retry.hide()
        self._set_busy(True)
        self._copy.setEnabled(False)
        self._copy_timer.stop()
        self._set_status(f"{self._phase}…", "info")
        self._elapsed.start()

    def prepare_followup(self, prompt: str) -> None:
        """A later turn reusing the in-memory screenshot."""
        self._prompt.setText(prompt)
        self._prompt.setReadOnly(True)
        self._busy = True
        self._started = time.monotonic()
        self._phase = f"Thinking with {self._model}"
        self._retry.hide()
        self._set_busy(True)
        self._copy_timer.stop()
        self._answer_text += f"\n\n---\n\n**You:** {prompt}\n\n"
        self._show_answer_area()
        self._render_markdown()
        self._set_status(f"{self._phase}…", "info")
        self._elapsed.start()

    def show_processing(self, model: str | None = None) -> None:
        if model:
            self._model = model
        if not self._busy:
            return
        if not self._phase.startswith("Answering"):
            self._phase = f"Thinking with {self._model}"
        self._show_answer_area()
        self._set_status(f"{self._phase}…", "info")
        self.adjustSize()
        self._position()
        self.show()
        self.raise_()
        self._activate()

    def append_chunk(self, text: str) -> None:
        if not self._busy or not text:
            return
        self._show_answer_area()
        if not self._answer_text.strip():
            self._phase = "Answering"
            self._set_status(f"Answering · {self._model}", "info")
        self._answer_text += text
        cursor = self._answer.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(text)
        self._answer.setTextCursor(cursor)
        self._answer.ensureCursorVisible()
        self._copy.setEnabled(True)

    def finish_answer(
        self,
        stats=None,
        *,
        can_follow_up: bool = True,
        context_full: bool = False,
        followups_left: int | None = None,
        tokens_left: int | None = None,
        budget_low: bool = False,
    ) -> None:
        if not self._busy:
            return
        self._elapsed.stop()
        self._busy = False
        self._context_full = bool(context_full and can_follow_up)
        self._followups_left = (
            max(0, followups_left)
            if can_follow_up and not self._context_full and followups_left is not None
            else None
        )
        self._tokens_left = (
            max(0, tokens_left)
            if can_follow_up
            and not self._context_full
            and self._followups_left is not None
            and tokens_left is not None
            else None
        )
        self._budget_low = bool(budget_low and self._tokens_left is not None)
        self._set_busy(False)
        self._retry.hide()
        self._show_answer_area()
        if not self._answer_text.strip():
            self._answer_text = "(The model returned no text.)"
        self._render_markdown()
        elapsed = max(1, int(round(time.monotonic() - self._started)))
        summary = f"Done in {elapsed} s"
        if stats is not None:
            tokens = getattr(stats, "eval_count", 0) or 0
            rate = getattr(stats, "tokens_per_second", 0.0) or 0.0
            if tokens:
                summary += f" · {tokens} tokens"
            if rate:
                summary += f" · {rate:.1f} tok/s"
        if self._context_full:
            summary += " · context full"
        self._done_status = summary
        self._set_status(summary, "ok")
        self._copy.setEnabled(bool(self._answer_text.strip()))
        if self._context_full:
            self._prompt.clear()
            self._prompt.setPlaceholderText(
                "Context full — press Clear to start over."
            )
            self._prompt.setReadOnly(True)
        elif can_follow_up:
            self._prompt.clear()
            self._prompt.setPlaceholderText("Ask a follow-up…")
            self._prompt.setReadOnly(False)
            self._prompt.setFocus(Qt.FocusReason.OtherFocusReason)
        self.adjustSize()

    def show_error(self, message: str) -> None:
        self._elapsed.stop()
        if self._copy_timer.isActive():
            self._copy_timer.stop()
        self._busy = False
        self._context_full = False
        self._followups_left = None
        self._tokens_left = None
        self._budget_low = False
        self._answer_text = ""
        self._set_busy(False)
        self._prompt.setReadOnly(False)
        self._prompt.setPlaceholderText("Ask about your screen…")
        self._answer.setPlainText(message)
        self._show_answer_area()
        self._retry.show()
        self._done_status = "Something went wrong"
        self._set_status(self._done_status, "error")
        self._copy.setEnabled(bool(message.strip()))
        self.adjustSize()
        self._position()
        self.show()
        self.raise_()
        self._activate()

    def begin_region_hint(self, width: int, height: int) -> None:
        self._region_text = f"Selected area {width} × {height} px"
        self._region_label.setText(self._region_text)
        self._region_label.show()
        self._set_status("Add an instruction, or pick a preset above.", "info")

    def fill_prompt(self, prompt: str) -> None:
        if self._busy or self._context_full:
            return
        self._prompt.setText(prompt)
        self._prompt.setFocus(Qt.FocusReason.OtherFocusReason)
        self._prompt.selectAll()

    def current_prompt(self) -> str:
        return self._prompt.text()

    def is_busy(self) -> bool:
        return self._busy

    def context_full(self) -> bool:
        return self._context_full

    def focus_prompt(self) -> None:
        self._prompt.setFocus(Qt.FocusReason.OtherFocusReason)
        self._prompt.selectAll()

    # -- internals ------------------------------------------------------

    def _show_answer_area(self) -> None:
        self._answer.setMinimumHeight(ANSWER_HEIGHT)
        self._answer.show()

    def _render_markdown(self) -> None:
        self._answer.setMarkdown(self._answer_text)
        cursor = self._answer.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        self._answer.setTextCursor(cursor)
        self._answer.ensureCursorVisible()

    def _set_busy(self, busy: bool) -> None:
        can_ask = not busy and not self._context_full
        self._ask.setEnabled(can_ask)
        for button in self._preset_buttons:
            button.setEnabled(can_ask)
        self._region_button.setEnabled(not busy)
        self._clear.setEnabled(not busy)
        if (
            busy
            or self._followups_left is None
            or self._tokens_left is None
            or self._context_full
        ):
            self._counter.hide()
        else:
            self._counter.setText(
                f"{self._followups_left} left · {self._tokens_left:,} tok"
            )
            self._counter.setProperty(
                "state", "low" if self._budget_low else "normal"
            )
            style = self._counter.style()
            style.unpolish(self._counter)
            style.polish(self._counter)
            self._counter.show()
        if busy:
            self._retry.hide()

    def _submit(self) -> None:
        text = self._prompt.text().strip()
        if self._busy or self._context_full:
            return
        if not text:
            self._set_status("Type an instruction first.", "error")
            self._prompt.setFocus(Qt.FocusReason.OtherFocusReason)
            return
        self.submitted.emit(text)

    def _request_cancel(self) -> None:
        self.cancelled.emit()

    def _clear_context(self) -> None:
        self.reset()
        self.context_cleared.emit()
        self.focus_prompt()

    def _copy_answer(self) -> None:
        text = self._answer_text.strip() or self._answer.toPlainText().strip()
        if not text:
            self._set_status("Nothing to copy yet.", "info")
            return
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(text)
        self._set_status("Copied to clipboard", "ok")
        self._copy_timer.start(1600)

    def _restore_status(self) -> None:
        self._set_status(self._done_status, "ok" if not self._busy else "info")

    def _tick(self) -> None:
        if not self._busy:
            return
        seconds = max(1, int(time.monotonic() - self._started))
        self._set_status(f"{self._phase}… {seconds} s", "info")

    def _set_status(self, text: str, kind: str = "info") -> None:
        self._status.setText(text)
        self._status.setProperty("state", kind)
        style = self._status.style()
        style.unpolish(self._status)
        style.polish(self._status)

    def _activate(self) -> None:
        self.activateWindow()
        handle = self.windowHandle()
        if handle is not None:
            handle.requestActivate()

    def _position(self) -> None:
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        if screen is None:
            return
        geometry = screen.availableGeometry()
        x = geometry.left() + max(0, (geometry.width() - self.width()) // 2)
        y = geometry.top() + int(geometry.height() * 0.14)
        self.move(x, y)

    # -- window events --------------------------------------------------

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self._request_cancel()
            event.accept()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event) -> None:
        # Alt+F4 and the window manager's close button hide the overlay; the
        # daemon (not a second process) owns the lifetime.
        event.ignore()
        self._request_cancel()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(event)


def shortcut_hint(cfg: Config) -> str:
    return describe_shortcut(cfg.hotkey)
