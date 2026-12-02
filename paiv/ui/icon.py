"""A small eye icon drawn in code, so there is no image asset to package."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap


def app_icon() -> QIcon:
    icon = QIcon()
    for size in (16, 22, 24, 32, 48, 64, 128):
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#5c7bf7"))
        radius = size * 0.28
        painter.drawRoundedRect(QRectF(0.5, 0.5, size - 1, size - 1), radius, radius)

        pen = QPen(QColor("#0b1020"))
        pen.setWidthF(max(1.2, size * 0.07))
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(
            QRectF(size * 0.21, size * 0.33, size * 0.58, size * 0.34)
        )

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#0b1020"))
        pupil = size * 0.16
        painter.drawEllipse(
            QRectF((size - pupil) / 2, (size - pupil) / 2, pupil, pupil)
        )
        painter.end()
        icon.addPixmap(pixmap)
    return icon
