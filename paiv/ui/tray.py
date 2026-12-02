"""The only always-visible UI: a small tray icon, never a taskbar window."""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from ..config import Config
from ..presets import PRESETS, Preset
from .icon import app_icon


class TrayIcon(QObject):
    toggle_requested = Signal()
    region_requested = Signal()
    preset_requested = Signal(str)
    settings_requested = Signal()
    autostart_toggled = Signal(bool)
    quit_requested = Signal()

    def __init__(
        self,
        cfg: Config,
        *,
        presets: tuple[Preset, ...] = PRESETS,
        can_region: bool = True,
        autostart_enabled: bool = False,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._tray = QSystemTrayIcon(app_icon(), self)
        self._tray.setToolTip("paiv — local AI screen assistant")

        menu = QMenu()
        self._menu = menu

        open_action = QAction("Open paiv", menu)
        open_action.triggered.connect(lambda: self.toggle_requested.emit())
        menu.addAction(open_action)

        self._region_action = QAction("Ask about a region…", menu)
        self._region_action.setEnabled(can_region)
        self._region_action.triggered.connect(lambda: self.region_requested.emit())
        menu.addAction(self._region_action)

        quick = menu.addMenu("Quick ask")
        for preset in presets:
            action = QAction(preset.label, quick)
            action.triggered.connect(
                lambda _checked=False, text=preset.prompt: self.preset_requested.emit(text)
            )
            quick.addAction(action)

        menu.addSeparator()
        settings_action = QAction("Settings…", menu)
        settings_action.triggered.connect(lambda: self.settings_requested.emit())
        menu.addAction(settings_action)

        self._autostart_action = QAction("Start at login", menu)
        self._autostart_action.setCheckable(True)
        self._autostart_action.setChecked(autostart_enabled)
        self._autostart_action.triggered.connect(
            lambda _checked=False: self.autostart_toggled.emit(
                self._autostart_action.isChecked()
            )
        )
        menu.addAction(self._autostart_action)

        menu.addSeparator()
        quit_action = QAction("Quit paiv", menu)
        quit_action.triggered.connect(lambda: self.quit_requested.emit())
        menu.addAction(quit_action)

        self._tray.setContextMenu(menu)
        self._tray.activated.connect(self._activated)
        self._tray.setToolTip(f"paiv · {cfg.model}")

    @staticmethod
    def is_available() -> bool:
        return QSystemTrayIcon.isSystemTrayAvailable()

    def show(self) -> None:
        self._tray.show()

    def hide(self) -> None:
        self._tray.hide()

    def set_autostart(self, enabled: bool) -> None:
        self._autostart_action.blockSignals(True)
        self._autostart_action.setChecked(enabled)
        self._autostart_action.blockSignals(False)

    def set_region_enabled(self, enabled: bool) -> None:
        self._region_action.setEnabled(enabled)

    def show_message(self, title: str, message: str) -> None:
        try:
            self._tray.showMessage(title, message, app_icon(), 4000)
        except Exception:
            pass

    def _activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in {
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        }:
            self.toggle_requested.emit()
