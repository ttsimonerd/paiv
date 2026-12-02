"""Read-only checks the wizard performs before it changes anything.

Nothing here installs software, downloads models or writes files. Each
function is injectable (``which``, ``probe``, ``run``) so the wizard's
decision logic can be tested without touching the machine.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Mapping, Sequence

from .. import hotkey

SUPPORTED_PYTHON_MIN = (3, 11)
SUPPORTED_PYTHON_MAX = (3, 13)
SUPPORTED_PYTHON_RANGE = "3.11 – 3.13"
PROBE_MARKER_MATCHED = "PAIV_PROBE_MATCHED"
PROBE_MARKER_TIMEOUT = "PAIV_PROBE_TIMEOUT"
PROBE_MARKER_UNAVAILABLE = "PAIV_PROBE_UNAVAILABLE"
PROBE_MARKER_ERROR = "PAIV_PROBE_ERROR"


@dataclass(frozen=True)
class PythonCandidate:
    command: tuple[str, ...]
    version: tuple[int, int, int] | None

    @property
    def path(self) -> str:
        return self.command[0]

    @property
    def version_text(self) -> str:
        if self.version is None:
            return "version unknown"
        return ".".join(str(part) for part in self.version)

    @property
    def supported(self) -> bool:
        return support_reason(self.version) is None

    @property
    def reason(self) -> str | None:
        return support_reason(self.version)

    def __str__(self) -> str:
        return f"{' '.join(self.command)} (Python {self.version_text})"


@dataclass(frozen=True)
class ProbeResult:
    matched: bool
    reason: str
    detail: str = ""


def support_reason(version: tuple[int, int, int] | None) -> str | None:
    """Why a Python version cannot run paiv, or ``None`` when it can."""
    if version is None:
        return "its version could not be determined"
    major_minor = version[:2]
    if major_minor < SUPPORTED_PYTHON_MIN:
        return f"too old: paiv needs Python {SUPPORTED_PYTHON_RANGE}"
    if major_minor > SUPPORTED_PYTHON_MAX:
        return (
            f"too new: PySide6 has no packages for Python {version[0]}.{version[1]} yet "
            f"(paiv needs {SUPPORTED_PYTHON_RANGE})"
        )
    return None


def probe_python_version(command: Sequence[str], *, timeout: float = 10.0) -> tuple[int, int, int] | None:
    """Ask an interpreter for its own version without importing anything."""
    script = "import sys; print('%d.%d.%d' % sys.version_info[:3])"
    try:
        completed = subprocess.run(
            [*command, "-c", script],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if completed.returncode != 0:
        return None
    for line in completed.stdout.splitlines():
        parts = line.strip().split(".")
        if len(parts) == 3 and all(part.isdigit() for part in parts):
            return (int(parts[0]), int(parts[1]), int(parts[2]))
    return None


def discover_interpreters(
    *,
    sys_executable: str | None = None,
    which: Callable[[str], str | None] = shutil.which,
    probe: Callable[[Sequence[str]], tuple[int, int, int] | None] | None = None,
    sys_platform: str | None = None,
    search_dirs: Sequence[str] | None = None,
) -> list[PythonCandidate]:
    """Find Python installs that could host the GUI, best candidates first."""
    plat = sys.platform if sys_platform is None else sys_platform
    probe = probe_python_version if probe is None else probe

    commands: list[tuple[str, ...]] = []
    executable = sys_executable if sys_executable is not None else sys.executable
    if executable:
        commands.append((executable,))

    if plat.startswith("win"):
        launcher = which("py")
        if launcher:
            for minor in (13, 12, 11):
                commands.append((launcher, f"-3.{minor}"))
        for name in ("python3", "python"):
            found = which(name)
            if found:
                commands.append((found,))
    else:
        for minor in (13, 12, 11):
            found = which(f"python3.{minor}")
            if found:
                commands.append((found,))

        if search_dirs is None:
            if plat == "darwin":
                search_dirs = ("/opt/homebrew/bin", "/usr/local/bin", "/usr/bin")
            else:
                search_dirs = ("/usr/local/bin", "/usr/bin")
        for directory in search_dirs:
            for minor in (13, 12, 11):
                candidate = Path(directory) / f"python3.{minor}"
                if candidate.is_file():
                    commands.append((str(candidate),))

        for name in ("python3",):
            found = which(name)
            if found:
                commands.append((found,))

    seen: set[str] = set()
    candidates: list[PythonCandidate] = []
    for command in commands:
        key = _command_key(command)
        if key in seen:
            continue
        seen.add(key)
        candidates.append(PythonCandidate(command=command, version=probe(command)))

    candidates.sort(key=_candidate_sort_key)
    return candidates


def _command_key(command: Sequence[str]) -> str:
    head = os.path.realpath(command[0]) if os.path.exists(command[0]) else command[0]
    return "|".join((head, *command[1:]))


def _candidate_sort_key(candidate: PythonCandidate):
    version = candidate.version or (0, 0, 0)
    return (0 if candidate.supported else 1, tuple(-part for part in version), candidate.path)


def python_install_hint(
    *,
    os_name: str,
    which: Callable[[str], str | None] = shutil.which,
) -> list[str]:
    """One copy-pasteable command, chosen for the OS, never invented."""
    if os_name == "windows":
        return [
            "Install Python 3.12 from https://www.python.org/downloads/windows/",
            "Tick “Add python.exe to PATH” in the installer, then run `paiv setup` again.",
        ]
    if os_name == "macos":
        return [
            "Install it with:  brew install python@3.12",
            "Then run `paiv setup` again.",
        ]
    if which("apt-get"):
        return [
            "Install it with:  sudo apt install python3.12 python3.12-venv",
            "Then run `paiv setup` again.",
        ]
    return [
        f"Install Python {SUPPORTED_PYTHON_RANGE} with your distribution's package manager,",
        "then run `paiv setup` again.",
    ]


def free_disk_gb(path: Path | str) -> float | None:
    """Free space on the filesystem holding ``path`` (or its nearest parent)."""
    current = Path(path)
    while not current.exists() and current != current.parent:
        current = current.parent
    try:
        usage = shutil.disk_usage(current)
    except OSError:
        return None
    return round(usage.free / (1024**3), 1)


def probe_shortcut(
    python: str,
    project_root: Path | str,
    shortcut: str,
    *,
    timeout: float = 20.0,
    run: Callable[..., subprocess.CompletedProcess] = subprocess.run,
    environ: Mapping[str, str] | None = None,
) -> ProbeResult:
    """Run the listener probe in the venv and interpret its markers.

    The probe is a separate process because pynput lives in paiv's private
    virtual environment, not in the interpreter running the wizard.
    """
    canonical = hotkey.normalize_shortcut(shortcut)
    root = str(project_root)
    env = dict(os.environ if environ is None else environ)
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = root + (os.pathsep + existing if existing else "")

    command = [
        python,
        "-m",
        "paiv.wizard.hotkey_probe",
        canonical,
        "--timeout",
        f"{timeout:g}",
    ]
    try:
        completed = run(
            command,
            cwd=root,
            capture_output=True,
            text=True,
            timeout=timeout + 15.0,
            env=env,
        )
    except subprocess.TimeoutExpired:
        return ProbeResult(False, "timeout", "the test did not finish")
    except OSError as exc:
        return ProbeResult(False, "unavailable", type(exc).__name__)

    output = (completed.stdout or "") + (completed.stderr or "")
    if PROBE_MARKER_MATCHED in output:
        return ProbeResult(True, "matched")
    if PROBE_MARKER_TIMEOUT in output:
        return ProbeResult(False, "timeout", "the shortcut was not pressed")
    if PROBE_MARKER_UNAVAILABLE in output:
        return ProbeResult(False, "unavailable", _last_marker_line(output, PROBE_MARKER_UNAVAILABLE))
    if PROBE_MARKER_ERROR in output:
        return ProbeResult(False, "error", _last_marker_line(output, PROBE_MARKER_ERROR))
    return ProbeResult(False, "error", f"the test exited with code {completed.returncode}")


def _last_marker_line(output: str, marker: str) -> str:
    for line in reversed(output.splitlines()):
        if marker in line:
            return line.strip()[:160]
    return marker


def has_graphical_session(env) -> bool:
    return env.session_type not in {"headless", "unknown"}


def wayland_shortcut_hint(environ: Mapping[str, str] | None = None) -> list[str]:
    """Per-desktop path to bind a custom shortcut, for Wayland users."""
    env = os.environ if environ is None else environ
    desktop = (env.get("XDG_CURRENT_DESKTOP") or "").lower()
    gnome = "GNOME: Settings → Keyboard → View and Customise Shortcuts → Custom → +"
    kde = "KDE:   System Settings → Shortcuts → Custom → Add Command…"
    if "gnome" in desktop or "unity" in desktop or "cinnamon" in desktop:
        return [gnome]
    if "kde" in desktop or "plasma" in desktop:
        return [kde]
    return [gnome, kde]
