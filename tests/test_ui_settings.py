from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")

from paiv.config import default_config  # noqa: E402
from paiv.ui.settings import SettingsWindow  # noqa: E402


@pytest.fixture
def settings(qt_app):
    window = SettingsWindow()
    yield window
    window.hide()
    window.deleteLater()


def open_settings(settings: SettingsWindow):
    cfg = default_config()
    settings.open_for(cfg, ["model-a", "model-b"], True)
    return cfg


def test_open_populates_current_values(settings):
    cfg = open_settings(settings)
    assert settings._model.currentText() == cfg.model
    assert settings._hotkey.text() == cfg.hotkey
    assert settings._monitor.currentData() == cfg.capture.monitor
    assert settings._max_followups.value() == cfg.context.max_followups
    assert settings._max_tokens.value() == cfg.context.max_tokens
    assert settings._autostart.isChecked()
    assert settings._save.isEnabled()


def test_combos_have_a_visible_chevron(settings):
    open_settings(settings)
    assert settings._model._chevron.text() == "▾"
    assert settings._monitor._chevron.text() == "▾"


def test_invalid_hotkey_does_not_emit(settings):
    saved = []
    settings.saved.connect(saved.append)
    open_settings(settings)

    settings._hotkey.setText("nonsense")
    settings._submit()

    assert saved == []
    assert settings._status.property("state") == "error"
    assert settings._save.isEnabled()


def test_valid_save_emits_normalised_values(settings):
    saved = []
    settings.saved.connect(saved.append)
    open_settings(settings)

    settings._model.setCurrentText("model-b")
    settings._hotkey.setText("ctrl+alt+k")
    settings._monitor.setCurrentIndex(settings._monitor.findData("primary"))
    settings._max_followups.setValue(3)
    settings._max_tokens.setValue(1_250)
    settings._autostart.setChecked(False)
    settings._submit()

    assert saved == [
        {
            "model": "model-b",
            "hotkey": "<ctrl>+<alt>+k",
            "monitor": "primary",
            "max_followups": 3,
            "max_tokens": 1_250,
            "autostart": False,
        }
    ]
    assert not settings._save.isEnabled()


def test_successful_apply_hides_the_window(settings):
    open_settings(settings)
    settings.apply_result(True, "Saved.")
    assert settings.isHidden()


def test_failed_apply_keeps_it_open(settings):
    open_settings(settings)
    settings.apply_result(False, "Autostart failed.")
    assert not settings.isHidden()
    assert settings._status.property("state") == "error"
