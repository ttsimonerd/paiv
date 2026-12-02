from __future__ import annotations

import json
import sys
import types

import pytest

from paiv import cli, config
from paiv.ipc import IPCError
from paiv.wizard import WizardResult


@pytest.fixture
def isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(cli.logging_setup, "setup_logging", lambda: tmp_path / "paiv.log")
    monkeypatch.setattr(cli, "_stdin_is_tty", lambda: True)
    monkeypatch.setattr(cli.time, "sleep", lambda _seconds: None)
    return tmp_path


def fake_wizard(monkeypatch, tmp_path, *, completed=True):
    captured = {}

    def run(**kwargs):
        captured.update(kwargs)
        return WizardResult(
            completed=completed,
            config=config.default_config(),
            config_path=tmp_path / "config.json",
            reason="" if completed else "stopped",
        )

    monkeypatch.setattr(cli, "run_wizard", run)
    return captured


def configured_config():
    loaded = config.default_config()
    loaded.wizard_completed = True
    return loaded


# -- setup ---------------------------------------------------------------


def test_version_flag(capsys):
    with pytest.raises(SystemExit) as info:
        cli.main(["--version"])
    assert info.value.code == 0
    assert "paiv 0.1.1" in capsys.readouterr().out


def test_setup_yes_runs_unattended(monkeypatch, tmp_path, isolated):
    captured = fake_wizard(monkeypatch, tmp_path)
    assert cli.main(["setup", "--yes"]) == 0
    assert captured["non_interactive"] is True
    assert captured["verify_hotkey"] is True
    assert captured["prompter"].interactive is False


def test_setup_skip_hotkey_flag(monkeypatch, tmp_path, isolated):
    captured = fake_wizard(monkeypatch, tmp_path)
    assert cli.main(["setup", "--yes", "--skip-hotkey-test"]) == 0
    assert captured["verify_hotkey"] is False


def test_setup_failure_exit_code(monkeypatch, tmp_path, isolated):
    fake_wizard(monkeypatch, tmp_path, completed=False)
    assert cli.main(["setup", "--yes"]) == 1


def test_no_terminal_falls_back_to_unattended(monkeypatch, tmp_path, isolated):
    monkeypatch.setattr(cli, "_stdin_is_tty", lambda: False)
    captured = fake_wizard(monkeypatch, tmp_path)
    assert cli.main(["setup"]) == 0
    assert captured["non_interactive"] is True


def test_first_run_without_config_starts_setup(monkeypatch, tmp_path, isolated):
    monkeypatch.setattr(cli.config, "load_config", lambda path=None: config.default_config())
    captured = fake_wizard(monkeypatch, tmp_path)
    assert cli.main([]) == 0
    assert captured, "the wizard should run on first launch"


def test_windowed_first_run_opens_console_setup(monkeypatch, tmp_path, isolated):
    from pathlib import Path

    monkeypatch.setattr(cli.config, "load_config", lambda path=None: config.default_config())
    monkeypatch.setattr(cli, "_is_windowed", lambda: True)
    monkeypatch.setattr(cli.paths, "console_executable", lambda: Path("/opt/paiv/paiv.exe"))
    calls = []
    monkeypatch.setattr(
        cli,
        "_popen_console",
        lambda command: calls.append(command) or True,
    )

    assert cli.main([]) == 0
    assert calls == [["/opt/paiv/paiv.exe", "setup", "--pause"]]


def test_configured_default_toggles(monkeypatch, isolated):
    monkeypatch.setattr(cli.config, "load_config", lambda path=None: configured_config())
    monkeypatch.setattr(cli, "_toggle", lambda: 7)
    assert cli.main([]) == 7


# -- toggle / quit -------------------------------------------------------


def test_toggle_forwards_to_a_running_daemon(monkeypatch, isolated):
    monkeypatch.setattr(cli.config, "load_config", lambda path=None: configured_config())
    calls = []
    monkeypatch.setattr(cli, "send_command", lambda command, **kwargs: calls.append(command) or {})
    assert cli.main(["toggle"]) == 0
    assert calls == ["toggle"]


def test_toggle_spawns_and_waits_for_the_daemon(monkeypatch, isolated):
    monkeypatch.setattr(cli.config, "load_config", lambda path=None: configured_config())
    calls = {"send": 0}

    def send(command, **kwargs):
        calls["send"] += 1
        if calls["send"] <= 3:
            raise IPCError("not running")
        return {}

    monkeypatch.setattr(cli, "send_command", send)
    monkeypatch.setattr(cli, "_spawn_daemon", lambda: True)
    assert cli.main(["toggle"]) == 0
    assert calls["send"] == 4


def test_toggle_reports_when_the_daemon_never_starts(monkeypatch, isolated, capsys):
    monkeypatch.setattr(cli.config, "load_config", lambda path=None: configured_config())
    monkeypatch.setattr(cli, "send_command", lambda command, **kwargs: (_ for _ in ()).throw(IPCError("no")))
    monkeypatch.setattr(cli, "_spawn_daemon", lambda: True)
    assert cli.main(["toggle"]) == 1
    assert "did not start" in capsys.readouterr().err


def test_toggle_without_setup(monkeypatch, isolated):
    monkeypatch.setattr(cli.config, "load_config", lambda path=None: config.default_config())
    assert cli.main(["toggle"]) == 1


def test_quit_reports_success(monkeypatch, isolated, capsys):
    monkeypatch.setattr(cli, "send_command", lambda command, **kwargs: {})
    assert cli.main(["quit"]) == 0
    assert "stopped" in capsys.readouterr().out


def test_quit_when_not_running(monkeypatch, isolated, capsys):
    def send(command, **kwargs):
        raise IPCError("not running")

    monkeypatch.setattr(cli, "send_command", send)
    assert cli.main(["quit"]) == 0
    assert "not running" in capsys.readouterr().out


# -- run -----------------------------------------------------------------


def test_run_requires_setup(monkeypatch, isolated):
    monkeypatch.setattr(cli.config, "load_config", lambda path=None: config.default_config())
    assert cli.main(["run"]) == 1


def test_run_explains_a_missing_overlay(monkeypatch, isolated):
    monkeypatch.setattr(cli.config, "load_config", lambda path=None: configured_config())
    monkeypatch.setitem(sys.modules, "paiv.ui.app", None)
    assert cli.main(["run"]) == 1


def test_frozen_spawn_uses_the_windowed_daemon(monkeypatch, isolated):
    from pathlib import Path

    calls = []
    monkeypatch.setattr(cli.paths, "is_frozen", lambda: True)
    monkeypatch.setattr(cli.paths, "daemon_executable", lambda: Path("/opt/paiv/paivw"))
    monkeypatch.setattr(
        cli,
        "_popen_detached",
        lambda command, cwd, env: calls.append((command, cwd, env)) or True,
    )

    assert cli._spawn_daemon() is True
    assert calls == [(["/opt/paiv/paivw", "run"], None, None)]


def test_run_calls_the_daemon(monkeypatch, isolated):
    monkeypatch.setattr(cli.config, "load_config", lambda path=None: configured_config())
    fake = types.ModuleType("paiv.ui.app")
    fake.run_daemon = lambda loaded: 5
    monkeypatch.setitem(sys.modules, "paiv.ui.app", fake)
    assert cli.main(["run"]) == 5


# -- config --------------------------------------------------------------


def test_config_prints_settings(monkeypatch, isolated, capsys):
    monkeypatch.setattr(cli.config, "load_config", lambda path=None: configured_config())
    assert cli.main(["config"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["model"] == config.DEFAULT_MODEL
    assert payload["hotkey"] == config.DEFAULT_HOTKEY


def test_config_updates_values(monkeypatch, isolated, tmp_path):
    loaded = configured_config()
    monkeypatch.setattr(cli.config, "load_config", lambda path=None: loaded)
    saved = {}

    def save(cfg, path=None):
        saved["cfg"] = cfg
        return tmp_path / "config.json"

    monkeypatch.setattr(cli.config, "save_config", save)
    assert cli.main(["config", "--model", "my-model", "--hotkey", "ctrl+alt+k"]) == 0
    assert saved["cfg"].model == "my-model"
    assert saved["cfg"].hotkey == "<ctrl>+<alt>+k"


def test_config_rejects_invalid_hotkey(monkeypatch, isolated, capsys):
    monkeypatch.setattr(cli.config, "load_config", lambda path=None: configured_config())
    assert cli.main(["config", "--hotkey", "nonsense"]) == 2
    assert "modifier" in capsys.readouterr().err


def test_config_rejects_remote_ollama(monkeypatch, isolated):
    monkeypatch.setattr(cli.config, "load_config", lambda path=None: configured_config())
    assert cli.main(["config", "--ollama-url", "http://example.com:11434"]) == 2


def test_config_rejects_out_of_range_width(monkeypatch, isolated):
    monkeypatch.setattr(cli.config, "load_config", lambda path=None: configured_config())
    assert cli.main(["config", "--width", "2000"]) == 2


# -- autostart / doctor --------------------------------------------------


def test_autostart_remove(monkeypatch, isolated, capsys):
    monkeypatch.setattr(cli.autostart_module, "disable", lambda: True)
    assert cli.main(["autostart", "--remove"]) == 0
    assert "no longer" in capsys.readouterr().out


def test_autostart_failure_is_reported(monkeypatch, isolated):
    def fail(*args, **kwargs):
        raise cli.autostart_module.AutostartError("install first")

    monkeypatch.setattr(cli.autostart_module, "enable", fail)
    assert cli.main(["autostart"]) == 1


def test_doctor_uses_the_report(monkeypatch, isolated):
    import paiv.doctor as doctor

    monkeypatch.setattr(doctor, "run_checks", lambda: [])
    monkeypatch.setattr(doctor, "print_report", lambda checks: 0)
    assert cli.main(["doctor"]) == 0


def test_unknown_command_is_rejected():
    with pytest.raises(SystemExit) as info:
        cli.main(["bogus"])
    assert info.value.code == 2
