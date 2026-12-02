from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")

from paiv.config import default_config  # noqa: E402
from paiv.presets import PRESETS  # noqa: E402
from paiv.ui.tray import TrayIcon  # noqa: E402


@pytest.fixture
def tray(qt_app):
    icon = TrayIcon(default_config(), can_region=True, autostart_enabled=False)
    yield icon
    icon.hide()
    icon.deleteLater()


def action(menu, text):
    return next(item for item in menu.actions() if item.text() == text)


def test_menu_contains_the_tray_actions(tray):
    texts = [item.text() for item in tray._menu.actions() if item.text()]
    assert texts[:2] == ["Open paiv", "Ask about a region…"]
    assert "Quick ask" in texts
    assert "Settings…" in texts
    assert "Start at login" in texts
    assert "Quit paiv" in texts


def test_quick_ask_emits_the_preset_prompt(tray):
    received = []
    tray.preset_requested.connect(received.append)
    quick = action(tray._menu, "Quick ask").menu()
    quick.actions()[0].trigger()
    assert received == [PRESETS[0].prompt]


def test_autostart_action_emits_and_updates_without_feedback(tray):
    received = []
    tray.autostart_toggled.connect(received.append)
    start = action(tray._menu, "Start at login")

    start.trigger()
    assert received == [True]

    tray.set_autostart(False)
    assert start.isChecked() is False
    assert received == [True]


def test_region_action_can_be_disabled(qt_app):
    icon = TrayIcon(default_config(), can_region=False)
    region = action(icon._menu, "Ask about a region…")
    assert region.isEnabled() is False
    icon.hide()
    icon.deleteLater()
