from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from paiv import config, platform
from paiv.ollama_client import ModelInfo, OllamaConnectionError, PullProgress
from paiv.wizard import Wizard, checks, install_ollama, install_python, ui


def make_env(*, ram=14.8, session="x11", supports=True):
    return platform.Environment(
        os_name="linux",
        session_type=session,
        capture_backend="mss" if supports else "portal",
        supports_global_hotkey=supports,
        display=":0",
        total_ram_gb=ram,
    )


class FakeClient:
    def __init__(self, models=(), events=()):
        self.models = list(models)
        self.events = list(events)
        self.pulled: list[str] = []

    def version(self):
        return "0.34.2"

    def list_models(self):
        return [ModelInfo(name=name) for name in self.models]

    def has_model(self, name):
        return True

    def pull_model(self, name):
        self.pulled.append(name)
        return iter(self.events)


class ScriptedClient(FakeClient):
    def version(self):
        raise OllamaConnectionError("not running")


def scripted(answers):
    iterator = iter(answers)

    def read(_prompt: str) -> str:
        try:
            return next(iterator)
        except StopIteration:
            raise EOFError from None

    return read


@pytest.fixture
def installed(monkeypatch):
    calls = {"create": [], "install": [], "verify": [], "probe": []}

    def fake_create(interpreter, target, **kwargs):
        target = Path(target)
        python = target / "bin" / "python"
        python.parent.mkdir(parents=True, exist_ok=True)
        python.write_text("")
        calls["create"].append(tuple(interpreter))
        return python

    def fake_install(python, **kwargs):
        calls["install"].append(python)

    def fake_verify(python, **kwargs):
        calls["verify"].append(python)
        return True, "6.12.1"

    monkeypatch.setattr(
        checks,
        "discover_interpreters",
        lambda **kwargs: [checks.PythonCandidate(("/usr/bin/python3.12",), (3, 12, 3))],
    )
    monkeypatch.setattr(checks, "probe_python_version", lambda command, **kwargs: (3, 12, 3))
    monkeypatch.setattr(checks, "free_disk_gb", lambda path: 100.0)
    monkeypatch.setattr(install_python, "create_venv", fake_create)
    monkeypatch.setattr(install_python, "install_packages", fake_install)
    monkeypatch.setattr(install_python, "verify_imports", fake_verify)
    return calls


def run_setup(
    tmp_path,
    *,
    inputs=None,
    models=(config.DEFAULT_MODEL,),
    client=None,
    env=None,
    config_payload=None,
    verify_hotkey=True,
):
    config_path = tmp_path / "paiv" / "config.json"
    if config_payload is not None:
        config_path.parent.mkdir(parents=True, exist_ok=True)
        config_path.write_text(json.dumps(config_payload), encoding="utf-8")

    writer = io.StringIO()
    interactive = inputs is not None
    prompter = ui.Prompter(
        input_fn=scripted(inputs or []),
        writer=writer,
        color=False,
        interactive=interactive,
    )
    wizard = Wizard(
        prompter=prompter,
        env=env if env is not None else make_env(),
        client=client if client is not None else FakeClient(models=models),
        config_path=config_path,
        non_interactive=not interactive,
        verify_hotkey=verify_hotkey,
        project_root=tmp_path / "project",
        sleep=lambda seconds: None,
    )
    result = wizard.run()
    return result, writer.getvalue(), config_path


def test_unattended_setup_installs_and_writes_config(tmp_path, installed):
    result, output, config_path = run_setup(tmp_path)

    assert result.completed is True
    saved = json.loads(config_path.read_text(encoding="utf-8"))
    assert saved["wizard_completed"] is True
    assert saved["model"] == config.DEFAULT_MODEL
    assert saved["hotkey"] == "<ctrl>+<alt>+<space>"
    assert installed["create"] == [("/usr/bin/python3.12",)]
    assert installed["install"]
    assert "Setup complete" in output
    assert "not verified" in output
    assert (config_path.parent / "venv" / "bin" / "paiv").exists()


def test_rerun_skips_installed_python_environment(tmp_path, installed):
    run_setup(tmp_path)
    result, output, _ = run_setup(tmp_path)

    assert result.completed is True
    assert len(installed["create"]) == 1, "the venv must not be rebuilt on a re-run"
    assert len(installed["install"]) == 1
    assert "Dependencies already installed" in output


def test_missing_model_is_downloaded_with_progress(tmp_path, installed):
    client = FakeClient(
        models=(),
        events=[
            PullProgress(status="pulling", completed=50, total=100, digest="sha256:a"),
            PullProgress(status="pulling", completed=100, total=100, digest="sha256:a"),
            PullProgress(status="success", done=True),
        ],
    )
    result, output, config_path = run_setup(tmp_path, client=client)

    assert result.completed is True
    assert client.pulled == [config.DEFAULT_MODEL]
    assert "is ready" in output
    assert "Downloading done" in output


def test_ollama_down_stops_before_writing_config(tmp_path, installed, monkeypatch):
    monkeypatch.setattr(
        install_ollama,
        "status",
        lambda client, **kwargs: install_ollama.OllamaStatus(binary=None, running=False),
    )
    result, output, config_path = run_setup(tmp_path)

    assert result.completed is False
    assert config_path.exists() is False
    assert "Ollama is not running" in result.reason
    assert "not installed" in output


def test_no_supported_python_stops_with_instructions(tmp_path, installed, monkeypatch):
    monkeypatch.setattr(
        checks,
        "discover_interpreters",
        lambda **kwargs: [checks.PythonCandidate(("python3",), (3, 15, 2))],
    )
    result, output, config_path = run_setup(tmp_path)

    assert result.completed is False
    assert config_path.exists() is False
    assert "No usable Python" in output
    assert "3.15.2" in output


def test_unknown_config_keys_survive_setup(tmp_path, installed):
    result, _, config_path = run_setup(
        tmp_path,
        config_payload={
            "future_flag": True,
            "capture": {"future_capture": "keep-me"},
            "hotkey": "ctrl+alt+k",
        },
    )

    assert result.completed is True
    saved = json.loads(config_path.read_text(encoding="utf-8"))
    assert saved["future_flag"] is True
    assert saved["capture"]["future_capture"] == "keep-me"
    assert saved["hotkey"] == "<ctrl>+<alt>+k"


def test_hand_configured_model_is_kept_and_not_downloaded(tmp_path, installed):
    result, _, config_path = run_setup(
        tmp_path,
        models=("my-vision:latest", config.DEFAULT_MODEL),
        config_payload={"model": "my-vision:latest", "hotkey": "ctrl+alt+k"},
    )

    assert result.completed is True
    saved = json.loads(config_path.read_text(encoding="utf-8"))
    assert saved["model"] == "my-vision:latest"


def test_hotkey_retry_after_failed_press(tmp_path, installed, monkeypatch):
    results = [
        checks.ProbeResult(False, "timeout", "the shortcut was not pressed"),
        checks.ProbeResult(True, "matched"),
    ]
    calls = []

    def fake_probe(python, root, shortcut, **kwargs):
        calls.append(shortcut)
        return results.pop(0)

    monkeypatch.setattr(checks, "probe_shortcut", fake_probe)
    result, output, config_path = run_setup(
        tmp_path, inputs=["1", "", "y", "ctrl+alt+k"]
    )

    assert result.completed is True
    assert calls == ["<ctrl>+<alt>+<space>", "<ctrl>+<alt>+k"]
    saved = json.loads(config_path.read_text(encoding="utf-8"))
    assert saved["hotkey"] == "<ctrl>+<alt>+k"
    assert "did not reach paiv" in output
    assert "reached paiv" in output
    assert "(verified)" in output


def test_invalid_shortcut_is_explained_and_retried(tmp_path, installed, monkeypatch):
    monkeypatch.setattr(
        checks, "probe_shortcut", lambda *args, **kwargs: checks.ProbeResult(True, "matched")
    )
    result, output, _ = run_setup(tmp_path, inputs=["1", "ctrl+banana", "ctrl+alt+k"])

    assert result.completed is True
    assert "is not a key paiv can bind" in output


def test_unavailable_probe_saves_unverified_shortcut(tmp_path, installed, monkeypatch):
    monkeypatch.setattr(
        checks,
        "probe_shortcut",
        lambda *args, **kwargs: checks.ProbeResult(False, "unavailable", "listener did not start"),
    )
    result, output, _ = run_setup(tmp_path, inputs=["1", ""])

    assert result.completed is True
    assert "Could not test the shortcut" in output
    assert "not verified" in output


def test_wayland_explains_de_binding_and_skips_probe(tmp_path, installed, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("must not run an in-app hotkey probe on Wayland")

    monkeypatch.setattr(checks, "probe_shortcut", forbidden)
    result, output, config_path = run_setup(
        tmp_path,
        inputs=["1"],
        env=make_env(session="wayland", supports=False),
    )

    assert result.completed is True
    assert "Wayland does not let an app capture a global shortcut" in output
    assert "Command:" in output
    assert "bind it in your desktop settings" in output
    assert json.loads(config_path.read_text(encoding="utf-8"))["wizard_completed"] is True


def test_save_failure_is_reported(tmp_path, installed, monkeypatch):
    def broken_save(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr("paiv.wizard.config_module.save_config", broken_save)
    result, output, _ = run_setup(tmp_path)

    assert result.completed is False
    assert "Could not write" in result.reason
    assert "Could not write" in output


def test_hotkey_test_can_be_disabled(tmp_path, installed, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("hotkey test disabled, probe must not run")

    monkeypatch.setattr(checks, "probe_shortcut", forbidden)
    result, output, _ = run_setup(tmp_path, verify_hotkey=False)

    assert result.completed is True
    assert "skipping the press test" in output


def test_configured_cloud_model_is_not_reported_as_missing(
    tmp_path, installed, monkeypatch
):
    monkeypatch.setattr(platform, "ollama_signed_in", lambda *args, **kwargs: True)
    client = FakeClient(models=(config.DEFAULT_MODEL,))
    result, output, config_path = run_setup(
        tmp_path,
        client=client,
        config_payload={
            "model": "gemma4:31b-cloud",
            "hotkey": "ctrl+alt+k",
            "wizard_completed": True,
        },
    )

    assert result.completed is True
    assert "is not installed in Ollama" not in output
    assert "runs in Ollama's cloud" in output
    assert client.pulled == [], "a cloud model must not be downloaded"
    saved = json.loads(config_path.read_text(encoding="utf-8"))
    assert saved["model"] == "gemma4:31b-cloud"
