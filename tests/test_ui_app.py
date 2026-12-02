from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QObject, Signal  # noqa: E402

from paiv import config, platform  # noqa: E402
from paiv.ui import app as app_module  # noqa: E402
from paiv.ui.app import _Daemon  # noqa: E402
from paiv.ui.coach import TrayCoach  # noqa: E402


class FakeWorker(QObject):
    finished = Signal()
    chunk = Signal(str)


@pytest.fixture
def daemon(qt_app):
    loaded = config.default_config()
    loaded.wizard_completed = True
    instance = _Daemon(qt_app, loaded, platform.detect_environment())
    yield instance
    instance.window.hide()
    instance.window.deleteLater()


def test_a_retired_worker_cannot_clear_the_current_worker(daemon):
    retired = FakeWorker()
    current = FakeWorker()
    daemon.worker = current
    retired.finished.connect(daemon._on_worker_finished)

    retired.finished.emit()

    assert daemon.worker is current


class FakeSettings:
    def __init__(self):
        self.results = []

    def apply_result(self, ok, message):
        self.results.append((ok, message))


def test_apply_settings_updates_the_context_budget(daemon, monkeypatch):
    saved = []
    monkeypatch.setattr(
        app_module.config_module,
        "save_config",
        lambda cfg: saved.append(cfg.to_dict()),
    )
    monkeypatch.setattr(app_module.autostart, "is_enabled", lambda: False)
    settings = FakeSettings()
    daemon.settings = settings
    cfg = daemon.cfg

    daemon._apply_settings(
        {
            "model": cfg.model,
            "hotkey": cfg.hotkey,
            "monitor": cfg.capture.monitor,
            "max_followups": 2,
            "max_tokens": 1_500,
            "autostart": False,
        }
    )

    assert cfg.context.max_followups == 2
    assert cfg.context.max_tokens == 1_500
    assert saved[-1]["context"] == {"max_followups": 2, "max_tokens": 1_500}
    assert settings.results[-1][0] is True


def test_dismissing_the_coach_records_it_once(daemon, monkeypatch):
    saved = []
    monkeypatch.setattr(
        app_module.config_module,
        "save_config",
        lambda cfg: saved.append(cfg.tray_coach_seen),
    )
    daemon.coach = TrayCoach(daemon.cfg)

    daemon._dismiss_coach()
    daemon._dismiss_coach()

    assert daemon.cfg.tray_coach_seen is True
    assert saved == [True]
    assert daemon.coach is None


def test_a_retired_worker_chunk_is_ignored(daemon):
    retired = FakeWorker()
    current = FakeWorker()
    daemon.worker = current
    written = []
    daemon.window.append_chunk = written.append

    retired.chunk.connect(daemon._on_chunk)
    retired.chunk.emit("stale answer")
    assert written == []

    current.chunk.connect(daemon._on_chunk)
    current.chunk.emit("fresh answer")
    assert written == ["fresh answer"]
