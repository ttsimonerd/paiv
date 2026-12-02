"""OS-aware filesystem locations.

Every path is computed when it is asked for, so tests can override the
environment and a user who changes ``XDG_CONFIG_HOME`` is honoured without
restarting anything.
"""

from __future__ import annotations

import getpass
import os
import sys
import tempfile
from pathlib import Path

APP_NAME = "paiv"


def _platform() -> str:
    """Indirection so tests can simulate other operating systems."""
    return sys.platform


def is_windows() -> bool:
    return _platform().startswith("win")


def is_macos() -> bool:
    return _platform() == "darwin"


def is_frozen() -> bool:
    """True inside a PyInstaller (or similar) standalone build."""
    return bool(getattr(sys, "frozen", False))


def app_executable() -> Path:
    return Path(sys.executable)


def daemon_executable() -> Path:
    """The windowed companion when packaged, otherwise this interpreter.

    The package builds ``paiv`` (console, used for setup/CLI) next to
    ``paivw`` (no console, used for the daemon/autostart). Falling back to
    ``sys.executable`` keeps source checkouts and single-file builds working.
    """
    current = Path(sys.executable)
    if not is_frozen():
        return current
    name = "paivw.exe" if is_windows() else "paivw"
    companion = current.with_name(name)
    return companion if companion.is_file() else current


def console_executable() -> Path:
    """The console companion, used to open setup from the windowed app."""
    current = Path(sys.executable)
    if not is_frozen():
        return current
    name = "paiv.exe" if is_windows() else "paiv"
    companion = current.with_name(name)
    return companion if companion.is_file() else current


def _env_path(name: str) -> Path | None:
    value = os.environ.get(name)
    if not value:
        return None
    return Path(value).expanduser()


def config_dir() -> Path:
    """Directory holding config.json (and the venv created by the wizard)."""
    if is_windows():
        base = _env_path("APPDATA")
        if base is not None:
            return base / APP_NAME
        return Path.home() / "AppData" / "Roaming" / APP_NAME
    if is_macos():
        return Path.home() / "Library" / "Application Support" / APP_NAME
    base = _env_path("XDG_CONFIG_HOME")
    return (base if base is not None else Path.home() / ".config") / APP_NAME


def config_file() -> Path:
    return config_dir() / "config.json"


def log_dir() -> Path:
    if is_windows():
        base = _env_path("LOCALAPPDATA")
        if base is not None:
            return base / APP_NAME / "logs"
        return config_dir() / "logs"
    if is_macos():
        return Path.home() / "Library" / "Logs" / APP_NAME
    base = _env_path("XDG_STATE_HOME")
    return (base if base is not None else Path.home() / ".local" / "state") / APP_NAME / "logs"


def log_file() -> Path:
    return log_dir() / "paiv.log"


def runtime_dir() -> Path:
    """Small per-user directory for the IPC lock/socket; never durable data."""
    if is_windows():
        base = _env_path("LOCALAPPDATA")
        if base is not None:
            return base / APP_NAME / "run"
        return config_dir() / "run"
    base = _env_path("XDG_RUNTIME_DIR")
    if base is not None:
        return base / APP_NAME
    uid = os.getuid() if hasattr(os, "getuid") else getpass.getuser()
    return Path(tempfile.gettempdir()) / f"{APP_NAME}-{uid}"


def venv_dir() -> Path:
    """Virtual environment the wizard installs the runtime dependencies into."""
    return config_dir() / "venv"


def ensure_private_dir(path: Path) -> Path:
    """Create ``path`` (and parents) and restrict it to the current user."""
    path.mkdir(parents=True, exist_ok=True)
    if os.name == "posix":
        try:
            path.chmod(0o700)
        except OSError:
            pass
    return path
