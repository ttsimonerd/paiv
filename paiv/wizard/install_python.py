"""Virtual environment creation and dependency installation.

The wizard installs PySide6, mss, Pillow and pynput into a private venv under
the paiv config directory. Nothing is installed system-wide, so a broken
install can always be fixed by deleting that one directory.

pip's output is streamed so a 117 MB PySide6 download does not look frozen.
"""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Callable, Iterable, Sequence

#: Runtime dependency set from the architecture; nothing else is installed.
PACKAGES: tuple[str, ...] = (
    "PySide6>=6.5",
    "mss>=9.0",
    "Pillow>=10.0",
    "pynput>=1.7",
)

IMPORT_CHECK = "import PySide6, mss, PIL, pynput; print(PySide6.__version__)"
VENV_TIMEOUT = 300.0
PIP_TIMEOUT = 1800.0
IMPORT_TIMEOUT = 120.0

LineHandler = Callable[[str, str], None]
Runner = Callable[[list[str], LineHandler, float], int]


class InstallError(RuntimeError):
    """Installing the Python environment failed in a way worth explaining."""


def venv_python_path(venv: Path | str) -> Path:
    root = Path(venv)
    if sys.platform.startswith("win"):
        return root / "Scripts" / "python.exe"
    return root / "bin" / "python"


def launcher_path(venv: Path | str) -> Path:
    root = Path(venv)
    if sys.platform.startswith("win"):
        return root / "Scripts" / "paiv.cmd"
    return root / "bin" / "paiv"


def pip_install_command(python: str, packages: Iterable[str] = PACKAGES) -> list[str]:
    return [
        python,
        "-m",
        "pip",
        "install",
        "--disable-pip-version-check",
        "--no-input",
        *packages,
    ]


def create_venv(
    interpreter: Sequence[str],
    target: Path | str,
    *,
    run: Callable[..., subprocess.CompletedProcess] = subprocess.run,
    timeout: float = VENV_TIMEOUT,
) -> Path:
    """Create (or rebuild) the environment, returning its interpreter path."""
    path = Path(target)
    command = [*interpreter, "-m", "venv"]
    if path.exists():
        command.append("--clear")
    command.append(str(path))

    try:
        completed = run(command, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise InstallError("Creating the Python environment took too long; try again.") from None
    except OSError as exc:
        raise InstallError(
            f"Could not run {interpreter[0]}: {exc.strerror or type(exc).__name__}"
        ) from None

    if completed.returncode != 0:
        raise InstallError(_venv_failure(completed))
    python = venv_python_path(path)
    if not python.exists():
        raise InstallError("The environment was created but has no Python interpreter inside it.")
    return python


def _venv_failure(completed: subprocess.CompletedProcess) -> str:
    text = _completed_text(completed)
    lowered = text.lower()
    if "ensurepip" in lowered or "no module named 'venv'" in lowered or "no module named venv" in lowered:
        return (
            "This Python is missing its venv module.\n"
            "  On Debian/Ubuntu install the matching package, e.g.:\n"
            "    sudo apt install python3.12-venv\n"
            "  then run `paiv setup` again."
        )
    last = _last_line(text)
    detail = f"\n  {last}" if last else ""
    return f"Could not create the Python environment (exit {completed.returncode}).{detail}"


def install_packages(
    python: str,
    packages: Iterable[str] = PACKAGES,
    *,
    on_line: LineHandler | None = None,
    runner: Runner | None = None,
    timeout: float = PIP_TIMEOUT,
) -> None:
    """pip install the runtime set into ``python``'s environment."""
    command = pip_install_command(python, packages)
    handle: LineHandler = on_line if on_line is not None else (lambda _stream, _line: None)
    tail: list[str] = []

    def remember(stream: str, line: str) -> None:
        text = _clean_line(line)
        if not text:
            return
        tail.append(text)
        del tail[:-40]
        handle(stream, text)

    execute = runner if runner is not None else _run_process
    code = execute(command, remember, timeout)
    if code != 0:
        detail = "\n  ".join(tail[-6:]) if tail else "no output from pip"
        raise InstallError(f"Installing the Python packages failed (pip exit {code}).\n  {detail}")


def verify_imports(
    python: str,
    *,
    run: Callable[..., subprocess.CompletedProcess] = subprocess.run,
    timeout: float = IMPORT_TIMEOUT,
) -> tuple[bool, str]:
    """Check every runtime dependency imports; returns (ok, PySide6 version)."""
    try:
        completed = run(
            [python, "-c", IMPORT_CHECK],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return False, "the import check timed out"
    except OSError as exc:
        return False, type(exc).__name__

    if completed.returncode == 0:
        version = _last_line(completed.stdout or "") or "unknown"
        return True, version
    detail = _last_line(_completed_text(completed)) or f"exit {completed.returncode}"
    return False, detail[:200]


def write_launcher(python: str, launcher: Path | str, project_root: Path | str) -> Path:
    """Write the small ``paiv`` launcher used for the hotkey/autostart entry.

    The package is not installed with pip (there is no wheel yet), so the
    launcher points at this checkout through ``PYTHONPATH`` and always runs
    with the venv interpreter that has the GUI dependencies.
    """
    target = Path(launcher)
    root = str(Path(project_root).resolve())
    # abspath, not resolve(): a venv's python is a symlink to the base
    # interpreter, and following it would run the launcher outside the venv.
    python_text = os.path.abspath(python)

    if target.suffix.lower() in {".cmd", ".bat"}:
        content = (
            "@echo off\r\n"
            "rem Generated by paiv setup.\r\n"
            f'set "PYTHONPATH={root};%PYTHONPATH%"\r\n'
            f'"{python_text}" -m paiv %*\r\n'
        )
    else:
        content = (
            "#!/bin/sh\n"
            "# Generated by paiv setup.\n"
            f"export PYTHONPATH={shlex.quote(root)}${{PYTHONPATH:+:$PYTHONPATH}}\n"
            f'exec {shlex.quote(python_text)} -m paiv "$@"\n'
        )

    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8", newline="")
    if os.name == "posix" and target.suffix.lower() not in {".cmd", ".bat"}:
        target.chmod(0o755)
    return target


def _run_process(command: list[str], on_line: LineHandler, timeout: float) -> int:
    try:
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
    except OSError as exc:
        raise InstallError(
            f"Could not run {command[0]}: {exc.strerror or type(exc).__name__}"
        ) from None

    try:
        assert process.stdout is not None
        for line in process.stdout:
            on_line("stdout", line)
        return process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
        raise InstallError("Installing the packages took too long; check the connection and try again.") from None


def _clean_line(line: str) -> str:
    # pip redraws progress bars with carriage returns; keep only the last frame.
    text = line.replace("\r", "\n").splitlines()[-1] if line else ""
    return text.strip()


def _completed_text(completed: subprocess.CompletedProcess) -> str:
    for attribute in ("stderr", "stdout"):
        value = getattr(completed, attribute, "") or ""
        if isinstance(value, bytes):
            value = value.decode("utf-8", "replace")
        if value.strip():
            return value
    return ""


def _last_line(text: str) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[-1] if lines else ""
