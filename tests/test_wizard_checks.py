from __future__ import annotations

import os
import subprocess

import pytest

from paiv import hotkey
from paiv.wizard import checks


@pytest.mark.parametrize(
    ("version", "supported"),
    [
        ((3, 10, 14), False),
        ((3, 11, 0), True),
        ((3, 12, 3), True),
        ((3, 13, 1), True),
        ((3, 14, 0), False),
        ((3, 15, 2), False),
        (None, False),
    ],
)
def test_support_reason(version, supported):
    reason = checks.support_reason(version)
    assert (reason is None) is supported


def test_too_new_explains_pyside6():
    reason = checks.support_reason((3, 15, 2))
    assert reason is not None
    assert "PySide6" in reason
    assert "3.11 – 3.13" in reason


def test_discover_sorts_supported_before_unsupported_and_newest_first():
    versions = {
        "/opt/fake/python3": (3, 15, 2),
        "/opt/fake/python3.13": (3, 13, 1),
        "/opt/fake/python3.12": (3, 12, 3),
    }

    def which(name):
        path = f"/opt/fake/{name}"
        return path if path in versions else None

    candidates = checks.discover_interpreters(
        sys_executable="/opt/fake/python3.12",
        which=which,
        probe=lambda command: versions.get(command[0]),
        sys_platform="linux",
        search_dirs=(),
    )
    assert [(c.path, c.version) for c in candidates] == [
        ("/opt/fake/python3.13", (3, 13, 1)),
        ("/opt/fake/python3.12", (3, 12, 3)),
        ("/opt/fake/python3", (3, 15, 2)),
    ]
    assert candidates[0].supported is True
    assert candidates[-1].supported is False


def test_discover_deduplicates_symlinked_interpreters(tmp_path):
    real = tmp_path / "python3.12"
    real.write_text("")
    link = tmp_path / "python3"
    os.symlink(real, link)

    candidates = checks.discover_interpreters(
        sys_executable=str(real),
        which=lambda name: str(link) if name == "python3" else None,
        probe=lambda command: (3, 12, 3),
        sys_platform="linux",
        search_dirs=(),
    )
    assert len(candidates) == 1


def test_discover_windows_uses_py_launcher():
    def probe(command):
        if command[0].endswith("py.exe"):
            return {"-3.13": (3, 13, 1), "-3.12": (3, 12, 3), "-3.11": (3, 11, 9)}.get(command[1])
        return (3, 15, 2)

    candidates = checks.discover_interpreters(
        sys_executable="C:/Python312/python.exe",
        which=lambda name: "C:/Windows/py.exe" if name == "py" else None,
        probe=probe,
        sys_platform="win32",
    )
    commands = [candidate.command for candidate in candidates]
    assert ("C:/Windows/py.exe", "-3.13") in commands
    assert ("C:/Windows/py.exe", "-3.12") in commands
    assert candidates[0].version == (3, 13, 1)


def test_python_install_hint_per_platform():
    windows = " ".join(checks.python_install_hint(os_name="windows"))
    assert "python.org" in windows
    macos = " ".join(checks.python_install_hint(os_name="macos"))
    assert "brew install python@3.12" in macos
    linux = " ".join(checks.python_install_hint(os_name="linux", which=lambda name: "/usr/bin/apt-get"))
    assert "apt install python3.12 python3.12-venv" in linux
    generic = " ".join(checks.python_install_hint(os_name="linux", which=lambda name: None))
    assert "package manager" in generic


def test_free_disk_walks_up_to_an_existing_parent(tmp_path):
    assert checks.free_disk_gb(tmp_path) > 0
    assert checks.free_disk_gb(tmp_path / "missing" / "deeper") > 0


def test_has_graphical_session():
    class Env:
        def __init__(self, session):
            self.session_type = session

    assert checks.has_graphical_session(Env("x11")) is True
    assert checks.has_graphical_session(Env("headless")) is False
    assert checks.has_graphical_session(Env("unknown")) is False


@pytest.mark.parametrize(
    ("desktop", "expected"),
    [
        ("GNOME", "GNOME:"),
        ("ubuntu:GNOME", "GNOME:"),
        ("KDE", "KDE:"),
        ("sway", "GNOME:"),
    ],
)
def test_wayland_hint_matches_desktop(desktop, expected):
    lines = checks.wayland_shortcut_hint({"XDG_CURRENT_DESKTOP": desktop})
    assert any(line.startswith(expected) for line in lines)
    if desktop == "sway":
        assert len(lines) == 2, "unknown desktops get both GNOME and KDE instructions"


class FakeRun:
    def __init__(self, stdout="", stderr="", code=0):
        self.stdout = stdout
        self.stderr = stderr
        self.code = code
        self.command = None
        self.kwargs = None

    def __call__(self, command, **kwargs):
        self.command = command
        self.kwargs = kwargs
        return subprocess.CompletedProcess(command, self.code, self.stdout, self.stderr)


def test_probe_shortcut_builds_command_and_env(tmp_path):
    runner = FakeRun(stdout="PAIV_PROBE_READY <ctrl>+<alt>+<space>\nPAIV_PROBE_MATCHED\n")
    result = checks.probe_shortcut(
        "/cfg/venv/bin/python",
        tmp_path,
        "ctrl+alt+space",
        timeout=12.0,
        run=runner,
        environ={"PYTHONPATH": "/existing"},
    )
    assert result.matched is True
    assert result.reason == "matched"
    assert runner.command == [
        "/cfg/venv/bin/python",
        "-m",
        "paiv.wizard.hotkey_probe",
        "<ctrl>+<alt>+<space>",
        "--timeout",
        "12",
    ]
    assert runner.kwargs["cwd"] == str(tmp_path)
    assert runner.kwargs["env"]["PYTHONPATH"].split(os.pathsep) == [str(tmp_path), "/existing"]
    assert runner.kwargs["timeout"] == pytest.approx(27.0)


def test_probe_shortcut_timeout_marker(tmp_path):
    result = checks.probe_shortcut(
        "python", tmp_path, "ctrl+alt+k", run=FakeRun(stdout="PAIV_PROBE_TIMEOUT\n")
    )
    assert result.matched is False
    assert result.reason == "timeout"


def test_probe_shortcut_unavailable_reports_reason(tmp_path):
    runner = FakeRun(stdout="PAIV_PROBE_UNAVAILABLE the keyboard listener did not start (X11)\n")
    result = checks.probe_shortcut("python", tmp_path, "ctrl+alt+k", run=runner)
    assert result.reason == "unavailable"
    assert "keyboard listener" in result.detail


def test_probe_shortcut_error_marker(tmp_path):
    result = checks.probe_shortcut(
        "python", tmp_path, "ctrl+alt+k", run=FakeRun(stdout="PAIV_PROBE_ERROR nope\n")
    )
    assert result.reason == "error"
    assert "nope" in result.detail


def test_probe_shortcut_without_markers_is_an_error(tmp_path):
    result = checks.probe_shortcut("python", tmp_path, "ctrl+alt+k", run=FakeRun(code=7))
    assert result.matched is False
    assert result.reason == "error"
    assert "7" in result.detail


def test_probe_shortcut_handles_missing_interpreter(tmp_path):
    def explode(command, **kwargs):
        raise FileNotFoundError(2, "No such file")

    result = checks.probe_shortcut("python", tmp_path, "ctrl+alt+k", run=explode)
    assert result.reason == "unavailable"


def test_probe_shortcut_handles_subprocess_timeout(tmp_path):
    def explode(command, **kwargs):
        raise subprocess.TimeoutExpired(command, 1)

    result = checks.probe_shortcut("python", tmp_path, "ctrl+alt+k", run=explode)
    assert result.reason == "timeout"


def test_probe_shortcut_validates_before_running(tmp_path):
    class NeverCalled:
        def __call__(self, *args, **kwargs):
            raise AssertionError("must not run an invalid shortcut")

    with pytest.raises(hotkey.HotkeyError):
        checks.probe_shortcut("python", tmp_path, "space", run=NeverCalled())
