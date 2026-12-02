from __future__ import annotations

import os

import pytest

from paiv import autostart


@pytest.fixture
def launcher(tmp_path):
    path = tmp_path / "venv" / "bin" / "paiv"
    path.parent.mkdir(parents=True)
    path.write_text("#!/bin/sh\n", encoding="utf-8")
    return path


def test_enable_writes_a_desktop_entry(tmp_path, monkeypatch, launcher):
    monkeypatch.setattr(autostart.paths, "is_windows", lambda: False)
    monkeypatch.setattr(autostart, "autostart_dir", lambda: tmp_path / "autostart")

    path = autostart.enable(launcher=launcher)
    assert path == tmp_path / "autostart" / "paiv.desktop"
    text = path.read_text(encoding="utf-8")
    assert "[Desktop Entry]" in text
    assert f'Exec="{launcher}" run' in text
    assert text.endswith("\n")
    assert autostart.is_enabled()
    if os.name == "posix":
        assert path.stat().st_mode & 0o777 == 0o644


def test_disable_removes_the_entry(tmp_path, monkeypatch, launcher):
    monkeypatch.setattr(autostart.paths, "is_windows", lambda: False)
    monkeypatch.setattr(autostart, "autostart_dir", lambda: tmp_path / "autostart")
    autostart.enable(launcher=launcher)

    assert autostart.disable() is True
    assert not autostart.entry_path().exists()
    assert autostart.disable() is False


def test_enable_requires_an_installed_launcher(tmp_path, monkeypatch):
    monkeypatch.setattr(autostart, "autostart_dir", lambda: tmp_path)
    with pytest.raises(autostart.AutostartError, match="paiv setup"):
        autostart.enable(launcher=tmp_path / "missing" / "paiv")


def test_windows_entry_uses_pythonw(tmp_path, monkeypatch):
    monkeypatch.setattr(autostart.paths, "is_windows", lambda: True)
    monkeypatch.setattr(autostart, "autostart_dir", lambda: tmp_path / "startup")
    scripts = tmp_path / "venv" / "Scripts"
    scripts.mkdir(parents=True)
    launcher = scripts / "paiv.cmd"
    launcher.write_text("@echo off\n", encoding="utf-8")
    (scripts / "pythonw.exe").write_bytes(b"")

    path = autostart.enable(launcher=launcher)
    assert path.name == "paiv.cmd"
    text = path.read_text(encoding="utf-8")
    assert "pythonw.exe" in text
    assert "PYTHONPATH=" in text
    assert "-m paiv run" in text


def test_frozen_build_uses_the_windowed_executable(tmp_path, monkeypatch):
    daemon = tmp_path / "paivw"
    daemon.write_text("", encoding="utf-8")
    monkeypatch.setattr(autostart.paths, "is_frozen", lambda: True)
    monkeypatch.setattr(autostart.paths, "daemon_executable", lambda: daemon)
    monkeypatch.setattr(autostart.paths, "is_windows", lambda: False)
    monkeypatch.setattr(autostart, "autostart_dir", lambda: tmp_path / "autostart")

    text = autostart.enable().read_text(encoding="utf-8")
    assert f'Exec="{daemon}" run' in text


def test_frozen_windows_entry_runs_the_exe_directly(tmp_path, monkeypatch):
    daemon = tmp_path / "paivw.exe"
    daemon.write_text("", encoding="utf-8")
    monkeypatch.setattr(autostart.paths, "is_frozen", lambda: True)
    monkeypatch.setattr(autostart.paths, "daemon_executable", lambda: daemon)
    monkeypatch.setattr(autostart.paths, "is_windows", lambda: True)
    monkeypatch.setattr(autostart, "autostart_dir", lambda: tmp_path / "startup")

    text = autostart.enable().read_text(encoding="utf-8")
    assert f'start "" "{daemon}" run' in text
    assert "PYTHONPATH" not in text


def test_special_characters_are_quoted(tmp_path, monkeypatch):
    monkeypatch.setattr(autostart.paths, "is_windows", lambda: False)
    monkeypatch.setattr(autostart, "autostart_dir", lambda: tmp_path)
    launcher = tmp_path / 'my "paiv" $HOME' / "paiv"
    launcher.parent.mkdir(parents=True)
    launcher.write_text("#!/bin/sh\n", encoding="utf-8")

    text = autostart.enable(launcher=launcher).read_text(encoding="utf-8")
    assert '\\"paiv\\"' in text
    assert "\\$HOME" in text
