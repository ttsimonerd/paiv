"""Drag a rectangle over the screen to capture just that area.

The selector is a tool window (no taskbar entry), covers the screen under the
pointer and dims everything except the rubber band. It emits global screen
coordinates; the daemon passes them straight to mss.
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QWidget

MIN_REGION = 8


class RegionSelector(QWidget):
    selected = Signal(QRect)
    cancelled = Signal()

    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setMouseTracking(True)
        self._origin: QPoint | None = None
        self._selection = QRect()
        self._origin_global = QPoint()
        self._finished = False

    def start(self) -> None:
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        if screen is None:
            self._finish()
            self.cancelled.emit()
            return
        geometry = screen.geometry()
        self._origin_global = geometry.topLeft()
        self.setGeometry(geometry)
        self.show()
        self.raise_()
        self.activateWindow()
        self.setFocus(Qt.FocusReason.OtherFocusReason)
        self.grabKeyboard()

    # -- painting -------------------------------------------------------

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(self.rect(), QColor(5, 8, 14, 130))

        if self._selection.isValid() and not self._selection.isEmpty():
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
            painter.fillRect(self._selection, Qt.GlobalColor.transparent)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            painter.setPen(QPen(QColor("#8ea8ff"), 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(self._selection.adjusted(1, 1, -1, -1))

            label = f"{self._selection.width()} × {self._selection.height()}"
            metrics = painter.fontMetrics()
            text_width = metrics.horizontalAdvance(label) + 14
            text_height = metrics.height() + 4
            x = min(max(6, self._selection.right() - text_width), self.width() - text_width - 6)
            y = min(self._selection.bottom() + 8, self.height() - text_height - 6)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(16, 19, 26, 230))
            painter.drawRoundedRect(QRect(x, y, text_width, text_height), 6, 6)
            painter.setPen(QColor("#e7ebf3"))
            painter.drawText(QRect(x, y, text_width, text_height), Qt.AlignmentFlag.AlignCenter, label)
        else:
            painter.setPen(QColor("#e7ebf3"))
            painter.drawText(
                self.rect().adjusted(0, 40, 0, 0),
                Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                "Drag to select an area  ·  Esc to cancel",
            )
        painter.end()

    # -- interaction ----------------------------------------------------

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            self._cancel()
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        self._origin = event.position().toPoint()
        self._selection = QRect(self._origin, self._origin)
        self.update()

    def mouseMoveEvent(self, event) -> None:
        if self._origin is None:
            return
        self._selection = QRect(self._origin, event.position().toPoint()).normalized()
        self.update()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton or self._origin is None:
            return
        self._selection = QRect(self._origin, event.position().toPoint()).normalized()
        if self._selection.width() < MIN_REGION or self._selection.height() < MIN_REGION:
            self._origin = None
            self._selection = QRect()
            self.update()
            return
        self._confirm()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self._cancel()
            return
        if event.key() in {Qt.Key.Key_Return, Qt.Key.Key_Enter} and not self._selection.isEmpty():
            self._confirm()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event) -> None:
        event.ignore()
        self._cancel()

    # -- finish ---------------------------------------------------------

    def _confirm(self) -> None:
        if self._finished:
            return
        rect = QRect(self._selection)
        rect.translate(self._origin_global)
        self._finish()
        self.selected.emit(rect)

    def _cancel(self) -> None:
        if self._finished:
            return
        self._finish()
        self.cancelled.emit()

    def _finish(self) -> None:
        self._finished = True
        self.releaseKeyboard()
        self.hide()
        self.deleteLater()
