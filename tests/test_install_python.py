from __future__ import annotations

import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from paiv.wizard import install_python


def make_venv(target: Path) -> Path:
    python = install_python.venv_python_path(target)
    python.parent.mkdir(parents=True, exist_ok=True)
    python.write_text("")
    return python


def test_pip_install_command_contains_only_runtime_dependencies():
    command = install_python.pip_install_command("/venv/bin/python")
    assert command[:5] == ["/venv/bin/python", "-m", "pip", "install", "--disable-pip-version-check"]
    assert command[-len(install_python.PACKAGES) :] == list(install_python.PACKAGES)
    assert install_python.PACKAGES == (
        "PySide6>=6.5",
        "mss>=9.0",
        "Pillow>=10.0",
        "pynput>=1.7",
    )


def test_create_venv_success_and_clear_on_rebuild(tmp_path):
    commands = []

    def run(command, **kwargs):
        commands.append(command)
        make_venv(Path(command[-1]))
        return subprocess.CompletedProcess(command, 0, "", "")

    target = tmp_path / "venv"
    python = install_python.create_venv(("/usr/bin/python3.12",), target, run=run)
    assert python == install_python.venv_python_path(target)
    assert python.exists()
    assert commands[0][:3] == ["/usr/bin/python3.12", "-m", "venv"]
    assert "--clear" not in commands[0]

    install_python.create_venv(("/usr/bin/python3.12",), target, run=run)
    assert "--clear" in commands[1]


def test_create_venv_explains_missing_venv_module(tmp_path):
    def run(command, **kwargs):
        stderr = (
            "Error: Command '['/usr/bin/python3.12', '-m', 'ensurepip', '--upgrade', '--default-pip']' "
            "returned non-zero exit status 1."
        )
        return subprocess.CompletedProcess(command, 1, "", stderr)

    with pytest.raises(install_python.InstallError) as info:
        install_python.create_venv(("/usr/bin/python3.12",), tmp_path / "venv", run=run)
    message = str(info.value)
    assert "venv module" in message
    assert "python3.12-venv" in message


def test_create_venv_reports_last_error_line(tmp_path):
    def run(command, **kwargs):
        return subprocess.CompletedProcess(command, 3, "", "first problem\nfinal problem")

    with pytest.raises(install_python.InstallError) as info:
        install_python.create_venv(("/usr/bin/python3.12",), tmp_path / "venv", run=run)
    assert "exit 3" in str(info.value)
    assert "final problem" in str(info.value)


def test_create_venv_missing_interpreter(tmp_path):
    def run(command, **kwargs):
        raise FileNotFoundError(2, "No such file")

    with pytest.raises(install_python.InstallError, match="Could not run"):
        install_python.create_venv(("/nope/python",), tmp_path / "venv", run=run)


def test_install_packages_streams_output():
    seen = []
    commands = []

    def runner(command, on_line, timeout):
        commands.append(command)
        on_line("stdout", "Collecting PySide6\n")
        on_line("stdout", "\n")
        on_line("stdout", "Successfully installed PySide6-6.12.1\n")
        return 0

    install_python.install_packages(
        "/venv/bin/python",
        on_line=lambda stream, line: seen.append((stream, line)),
        runner=runner,
    )
    assert commands[0] == install_python.pip_install_command("/venv/bin/python")
    assert seen == [
        ("stdout", "Collecting PySide6"),
        ("stdout", "Successfully installed PySide6-6.12.1"),
    ]


def test_install_packages_failure_includes_tail():
    def runner(command, on_line, timeout):
        on_line("stdout", "Collecting PySide6")
        on_line("stdout", "ERROR: No matching distribution found for PySide6")
        return 1

    with pytest.raises(install_python.InstallError) as info:
        install_python.install_packages("/venv/bin/python", runner=runner)
    message = str(info.value)
    assert "pip exit 1" in message
    assert "No matching distribution" in message


def test_install_packages_handles_missing_pip():
    def runner(command, on_line, timeout):
        raise install_python.InstallError("Could not run /venv/bin/python")

    with pytest.raises(install_python.InstallError):
        install_python.install_packages("/venv/bin/python", runner=runner)


def test_verify_imports_success_and_failure():
    def ok(command, **kwargs):
        return subprocess.CompletedProcess(command, 0, "6.12.1\n", "")

    assert install_python.verify_imports("/venv/bin/python", run=ok) == (True, "6.12.1")

    def broken(command, **kwargs):
        return subprocess.CompletedProcess(
            command, 1, "", "Traceback...\nModuleNotFoundError: No module named 'pynput'"
        )

    ready, detail = install_python.verify_imports("/venv/bin/python", run=broken)
    assert ready is False
    assert "pynput" in detail


def test_verify_imports_timeout_and_missing_python():
    def slow(command, **kwargs):
        raise subprocess.TimeoutExpired(command, 1)

    assert install_python.verify_imports("/venv/bin/python", run=slow) == (
        False,
        "the import check timed out",
    )

    def missing(command, **kwargs):
        raise FileNotFoundError(2, "No such file")

    ready, detail = install_python.verify_imports("/nope/python", run=missing)
    assert ready is False
    assert detail == "FileNotFoundError"


def test_write_launcher_uses_venv_path_without_following_symlinks(tmp_path):
    base = tmp_path / "base-python"
    base.write_text("")
    venv = tmp_path / "venv"
    python = make_venv(venv)
    python.unlink()
    os.symlink(base, python)

    launcher = install_python.write_launcher(str(python), tmp_path / "bin" / "paiv", tmp_path / "project")
    content = launcher.read_text(encoding="utf-8")
    assert str(python) in content, "the venv interpreter must be used, not its symlink target"
    assert str(base) not in content
    assert "PYTHONPATH=" in content
    assert "-m paiv" in content
    assert stat.S_IMODE(launcher.stat().st_mode) & 0o111


def test_write_launcher_windows_batch_file(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    python = tmp_path / "venv" / "Scripts" / "python.exe"
    python.parent.mkdir(parents=True)
    python.write_text("")
    launcher = install_python.write_launcher(str(python), tmp_path / "venv" / "Scripts" / "paiv.cmd", tmp_path)
    content = launcher.read_text(encoding="utf-8")
    assert content.startswith("@echo off")
    assert 'set "PYTHONPATH=' in content
    assert '"' + str(python) + '" -m paiv %*' in content


def test_venv_layout_per_platform(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    assert install_python.venv_python_path("/v") == Path("/v/bin/python")
    assert install_python.launcher_path("/v") == Path("/v/bin/paiv")

    monkeypatch.setattr(sys, "platform", "win32")
    assert install_python.venv_python_path("C:/v") == Path("C:/v/Scripts/python.exe")
    assert install_python.launcher_path("C:/v") == Path("C:/v/Scripts/paiv.cmd")
