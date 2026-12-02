from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QLabel, QPushButton  # noqa: E402

from paiv.config import default_config  # noqa: E402
from paiv.ui.coach import TrayCoach  # noqa: E402


@pytest.fixture
def coach(qt_app):
    cfg = default_config()
    widget = TrayCoach(cfg)
    yield widget
    widget.hide()
    widget.deleteLater()


def button(widget, text):
    return next(item for item in widget.findChildren(QPushButton) if item.text() == text)


def test_coach_names_every_discovery_point(coach):
    text = " ".join(label.text() for label in coach.findChildren(QLabel))
    assert "tray" in text.lower()
    assert "Ctrl + Alt + Space" in text
    assert "Select area" in text
    assert "Settings" in text
    assert "no taskbar window" in text


def test_got_it_dismisses_once(coach):
    dismissed = []
    coach.dismissed.connect(lambda: dismissed.append(True))

    button(coach, "Got it").click()
    button(coach, "Got it").click()

    assert dismissed == [True]
    assert coach.isHidden()


def test_open_settings_emits_instead_of_dismissing(coach):
    dismissed = []
    requested = []
    coach.dismissed.connect(lambda: dismissed.append(True))
    coach.settings_requested.connect(lambda: requested.append(True))

    button(coach, "Open settings").click()

    assert requested == [True]
    assert dismissed == []
