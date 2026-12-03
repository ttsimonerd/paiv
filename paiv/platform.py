"""Operating system, session and hardware detection.

All platform-specific branching for paiv lives here (and in ``capture.py`` /
``hotkey.py`` later). Nothing in this module touches the network.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping

CAPTURE_BACKEND_MSS = "mss"
CAPTURE_BACKEND_PORTAL = "portal"
CAPTURE_BACKEND_NONE = "none"


class PlatformError(RuntimeError):
    """A platform capability is unavailable or could not be queried."""


@dataclass(frozen=True)
class Environment:
    os_name: str
    session_type: str
    capture_backend: str
    supports_global_hotkey: bool
    display: str | None
    total_ram_gb: float | None
    notes: tuple[str, ...] = field(default=())

    @property
    def is_x11(self) -> bool:
        return self.session_type == "x11"

    @property
    def is_wayland(self) -> bool:
        return self.session_type == "wayland"

    @property
    def needs_portal_capture(self) -> bool:
        return self.capture_backend == CAPTURE_BACKEND_PORTAL


@dataclass(frozen=True)
class Monitor:
    index: int
    left: int
    top: int
    width: int
    height: int

    @property
    def geometry(self) -> str:
        return f"{self.width}x{self.height}+{self.left}+{self.top}"


def detect_environment(
    environ: Mapping[str, str] | None = None,
    sys_platform: str | None = None,
) -> Environment:
    """Describe the current machine without importing GUI or capture deps."""
    env = os.environ if environ is None else environ
    plat = sys.platform if sys_platform is None else sys_platform
    notes: list[str] = []

    if plat.startswith("win"):
        return Environment(
            os_name="windows",
            session_type="windows",
            capture_backend=CAPTURE_BACKEND_MSS,
            supports_global_hotkey=True,
            display=None,
            total_ram_gb=_ram_gb(plat),
        )

    if plat == "darwin":
        return Environment(
            os_name="macos",
            session_type="aqua",
            capture_backend=CAPTURE_BACKEND_NONE,
            supports_global_hotkey=False,
            display=None,
            total_ram_gb=_ram_gb(plat),
            notes=("macOS is not a supported target yet.",),
        )

    if not plat.startswith("linux"):
        return Environment(
            os_name="other",
            session_type="unknown",
            capture_backend=CAPTURE_BACKEND_NONE,
            supports_global_hotkey=False,
            display=None,
            total_ram_gb=_ram_gb(plat),
            notes=("Unsupported operating system.",),
        )

    declared = (env.get("XDG_SESSION_TYPE") or "").strip().lower()
    display = env.get("WAYLAND_DISPLAY") or env.get("DISPLAY") or None

    if env.get("WAYLAND_DISPLAY") or declared == "wayland":
        session_type = "wayland"
        capture_backend = CAPTURE_BACKEND_PORTAL
        supports_hotkey = False
        notes.append(
            "Wayland cannot give an app a global hotkey; bind a desktop shortcut "
            "to `paiv toggle` instead."
        )
        notes.append(
            "Screen capture goes through xdg-desktop-portal and may ask for "
            "permission; multi-monitor capture is reduced."
        )
    elif env.get("DISPLAY") or declared == "x11":
        session_type = "x11"
        capture_backend = CAPTURE_BACKEND_MSS
        supports_hotkey = True
    else:
        session_type = "headless"
        capture_backend = CAPTURE_BACKEND_NONE
        supports_hotkey = False
        notes.append("No graphical session detected.")

    return Environment(
        os_name="linux",
        session_type=session_type,
        capture_backend=capture_backend,
        supports_global_hotkey=supports_hotkey,
        display=display,
        total_ram_gb=_ram_gb(plat),
        notes=tuple(notes),
    )


def ollama_signed_in(environ: Mapping[str, str] | None = None) -> bool | None:
    """Best-effort check that Ollama has a cloud sign-in key on disk.

    ``ollama signin`` creates an SSH key pair that Ollama uses for cloud
    models; the public half lives in a per-OS location. A missing file is a
    strong hint that cloud models will fail, but its presence alone does not
    prove the key was added to an account. ``None`` means no path could be
    checked on this platform.
    """
    env = os.environ if environ is None else environ
    home = env.get("USERPROFILE") or env.get("HOME")
    candidates: list[Path] = []
    if home:
        candidates.append(Path(home) / ".ollama" / "id_ed25519.pub")
    if sys.platform.startswith("linux"):
        candidates.append(Path("/usr/share/ollama/.ollama/id_ed25519.pub"))
    if not candidates:
        return None
    return any(path.is_file() for path in candidates)


def list_monitors(backend: str | None = None) -> list[Monitor]:
    """Enumerate monitors for the mss capture backend.

    Raises ``PlatformError`` when the backend cannot enumerate monitors, so
    callers can explain the problem instead of showing an empty list.
    """
    if backend is None:
        backend = detect_environment().capture_backend
    if backend != CAPTURE_BACKEND_MSS:
        raise PlatformError(f"monitor enumeration is not available for the {backend!r} capture backend")
    try:
        import mss  # imported lazily: not needed for config, wizard checks, etc.
    except ImportError as exc:
        raise PlatformError("mss is not installed; run `paiv setup` to install it") from exc
    try:
        with mss.MSS() as grabber:
            raw_monitors = grabber.monitors[1:]
            return [
                Monitor(
                    index=index,
                    left=int(monitor["left"]),
                    top=int(monitor["top"]),
                    width=int(monitor["width"]),
                    height=int(monitor["height"]),
                )
                for index, monitor in enumerate(raw_monitors, start=1)
            ]
    except Exception as exc:  # mss raises platform/display-specific errors
        raise PlatformError(f"could not enumerate monitors: {type(exc).__name__}") from exc


def _ram_gb(sys_platform: str) -> float | None:
    total = _total_ram_bytes(sys_platform)
    if total is None:
        return None
    return round(total / (1024**3), 1)


def _total_ram_bytes(sys_platform: str) -> int | None:
    try:
        if sys_platform.startswith("win"):
            import ctypes

            class _MemoryStatusEx(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            status = _MemoryStatusEx()
            status.dwLength = ctypes.sizeof(_MemoryStatusEx)
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return None
            return int(status.ullTotalPhys)

        if hasattr(os, "sysconf"):
            pages = int(os.sysconf("SC_PHYS_PAGES"))
            page_size = int(os.sysconf("SC_PAGE_SIZE"))
            if pages > 0 and page_size > 0:
                return pages * page_size
    except (OSError, ValueError, AttributeError):
        return None
    return None
