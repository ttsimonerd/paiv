from __future__ import annotations

import os
import stat
import tempfile
from pathlib import Path

import pytest

from paiv import paths


@pytest.fixture(autouse=True)
def linux_home(monkeypatch, tmp_path):
    monkeypatch.setattr(paths, "_platform", lambda: "linux")
    monkeypatch.setenv("HOME", str(tmp_path))
    for variable in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_RUNTIME_DIR", "APPDATA", "LOCALAPPDATA"):
        monkeypatch.delenv(variable, raising=False)
    return tmp_path


def test_config_dir_uses_xdg_config_home(monkeypatch, tmp_path, linux_home):
    xdg = tmp_path / "xdg"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(xdg))
    assert paths.config_dir() == xdg / "paiv"
    assert paths.config_file() == xdg / "paiv" / "config.json"


def test_config_dir_falls_back_to_home(linux_home):
    assert paths.config_dir() == linux_home / ".config" / "paiv"


def test_windows_config_dir_uses_appdata(monkeypatch, tmp_path, linux_home):
    monkeypatch.setattr(paths, "_platform", lambda: "win32")
    appdata = tmp_path / "Roaming"
    monkeypatch.setenv("APPDATA", str(appdata))
    assert paths.config_dir() == appdata / "paiv"
    assert paths.log_dir() == appdata / "paiv" / "logs"


def test_windows_config_dir_without_appdata(monkeypatch, linux_home):
    monkeypatch.setattr(paths, "_platform", lambda: "win32")
    assert paths.config_dir() == linux_home / "AppData" / "Roaming" / "paiv"


def test_macos_config_dir(monkeypatch, linux_home):
    monkeypatch.setattr(paths, "_platform", lambda: "darwin")
    assert paths.config_dir() == linux_home / "Library" / "Application Support" / "paiv"
    assert paths.log_dir() == linux_home / "Library" / "Logs" / "paiv"


def test_log_dir_uses_xdg_state_home(monkeypatch, tmp_path, linux_home):
    state = tmp_path / "state"
    monkeypatch.setenv("XDG_STATE_HOME", str(state))
    assert paths.log_dir() == state / "paiv" / "logs"
    assert paths.log_file() == state / "paiv" / "logs" / "paiv.log"


def test_log_dir_falls_back_to_local_state(linux_home):
    assert paths.log_dir() == linux_home / ".local" / "state" / "paiv" / "logs"


def test_runtime_dir_uses_xdg_runtime_dir(monkeypatch, tmp_path, linux_home):
    runtime = tmp_path / "runtime"
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(runtime))
    assert paths.runtime_dir() == runtime / "paiv"


def test_runtime_dir_falls_back_to_temp_with_uid(linux_home):
    runtime = paths.runtime_dir()
    assert runtime.parent == Path(tempfile.gettempdir())
    assert runtime.name == f"paiv-{os.getuid()}"


def test_venv_dir_lives_under_config(monkeypatch, tmp_path, linux_home):
    xdg = tmp_path / "xdg"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(xdg))
    assert paths.venv_dir() == xdg / "paiv" / "venv"


def test_ensure_private_dir_creates_and_restricts(tmp_path):
    target = tmp_path / "nested" / "paiv"
    assert paths.ensure_private_dir(target) == target
    assert target.is_dir()
    if os.name == "posix":
        assert stat.S_IMODE(target.stat().st_mode) == 0o700
