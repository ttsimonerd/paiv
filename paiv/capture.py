"""Screen capture.

X11 and Windows use ``mss`` directly: no daemon, exact monitor geometry and the
monitor under the pointer. Wayland forbids unprivileged screen reads, so the
daemon falls back to a helper the user already has (``grim`` on wlroots,
``gnome-screenshot`` on GNOME, ``spectacle`` on KDE). That path grabs the whole
desktop and is explicitly reported as such.

Nothing here writes a screenshot anywhere persistent: helper tools need a
temporary file, which is created in the private runtime directory with mode
0600 and deleted before this module returns.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Mapping, Sequence

from . import paths
from .platform import (
    CAPTURE_BACKEND_MSS,
    CAPTURE_BACKEND_NONE,
    CAPTURE_BACKEND_PORTAL,
    detect_environment,
)

SCREENSHOT_TIMEOUT = 30.0


class CaptureError(RuntimeError):
    """A screenshot could not be taken; the message is shown to the user."""


@dataclass(frozen=True)
class RawCapture:
    """A screenshot before resizing/encoding.

    ``encoded`` is false for mss's raw BGRA buffer and true when a Wayland
    helper already produced a PNG. Helper captures have no known size until
    Pillow opens them, hence the zero dimensions.
    """

    data: bytes
    width: int
    height: int
    left: int = 0
    top: int = 0
    source: str = ""
    encoded: bool = False


def pick_monitor(
    monitors: Sequence[Mapping[str, int]],
    setting: str,
    cursor: tuple[int, int] | None = None,
) -> dict[str, int]:
    """Choose a region from an mss-style monitor list (index 0 = everything)."""
    if not monitors:
        raise CaptureError("No monitor was found to capture.")
    if setting == "all":
        return dict(monitors[0])

    primary = dict(monitors[1] if len(monitors) > 1 else monitors[0])
    if setting != "cursor" or cursor is None:
        return primary

    x, y = cursor
    for monitor in monitors[1:]:
        left = int(monitor["left"])
        top = int(monitor["top"])
        width = int(monitor["width"])
        height = int(monitor["height"])
        if left <= x < left + width and top <= y < top + height:
            return dict(monitor)
    return primary


def capture_screen(
    setting: str = "cursor",
    cursor: tuple[int, int] | None = None,
    *,
    backend: str | None = None,
    region: tuple[int, int, int, int] | None = None,
    mss_factory: Callable[[], object] | None = None,
    which: Callable[[str], str | None] = shutil.which,
    runner: Callable[..., subprocess.CompletedProcess] = subprocess.run,
) -> RawCapture:
    """Capture a monitor or an explicit region and return it in memory."""
    resolved = backend if backend is not None else detect_environment().capture_backend
    if resolved == CAPTURE_BACKEND_MSS:
        try:
            return _capture_mss(setting, cursor, region, mss_factory)
        except CaptureError:
            # mss talks to X11 directly and fails on some desktops (XWayland,
            # odd Xauthority setups, locked sessions). On a real Linux desktop
            # the session's own screenshot tool usually still works, so try
            # that before giving up. Tests inject mss_factory and keep the
            # plain mss error; region requests must not silently widen.
            if (
                mss_factory is None
                and region is None
                and sys.platform.startswith("linux")
            ):
                try:
                    return _capture_external(which=which, runner=runner)
                except CaptureError:
                    pass
            raise
    if resolved == CAPTURE_BACKEND_PORTAL:
        if region is not None:
            raise CaptureError(
                "Region capture needs X11 or Windows; on Wayland paiv captures the "
                "whole desktop."
            )
        return _capture_external(which=which, runner=runner)
    if resolved == CAPTURE_BACKEND_NONE:
        raise CaptureError("No screen capture backend is available in this session.")
    raise CaptureError(f"Unknown screen capture backend {resolved!r}.")


def _capture_mss(
    setting: str,
    cursor: tuple[int, int] | None,
    region: tuple[int, int, int, int] | None,
    mss_factory: Callable[[], object] | None,
) -> RawCapture:
    factory = mss_factory if mss_factory is not None else _default_mss_factory
    try:
        with factory() as grabber:
            monitors = list(grabber.monitors)
            selected = _region_dict(region) if region is not None else pick_monitor(monitors, setting, cursor)
            shot = grabber.grab(selected)
            width, height = int(shot.size[0]), int(shot.size[1])
            data = bytes(shot.bgra)
            return RawCapture(
                data=data,
                width=width,
                height=height,
                left=int(selected["left"]),
                top=int(selected["top"]),
                source="mss",
                encoded=False,
            )
    except CaptureError:
        raise
    except Exception as exc:  # mss raises display/backend-specific errors
        detail = str(exc).strip()
        detail = f"{type(exc).__name__}: {detail[:160]}" if detail else type(exc).__name__
        raise CaptureError(
            "Could not take a screenshot. Make sure the desktop session is running "
            f"and paiv can access the display ({detail})."
        ) from None


def _region_dict(region: tuple[int, int, int, int]) -> dict[str, int]:
    try:
        left, top, width, height = (int(value) for value in region)
    except (TypeError, ValueError):
        raise CaptureError("The selected region is not valid.") from None
    if width < 1 or height < 1:
        raise CaptureError("The selected region is empty; drag a rectangle first.")
    return {"left": left, "top": top, "width": width, "height": height}


def _default_mss_factory():
    import mss  # imported lazily so config/doctor work without a display

    return mss.MSS()


def _capture_external(
    *,
    which: Callable[[str], str | None],
    runner: Callable[..., subprocess.CompletedProcess],
) -> RawCapture:
    """Wayland: use whichever screenshot helper is installed."""
    failures: list[str] = []

    grim = which("grim")
    if grim:
        try:
            completed = _run(runner, [grim, "-t", "png", "-"])
        except CaptureError as exc:
            failures.append(f"grim: {exc}")
        else:
            if completed.returncode == 0 and completed.stdout:
                return RawCapture(
                    data=bytes(completed.stdout),
                    width=0,
                    height=0,
                    source="grim",
                    encoded=True,
                )
            failures.append(f"grim: {_failure_text(completed)}")

    for tool, build in (
        ("gnome-screenshot", lambda path: ["-f", path]),
        ("spectacle", lambda path: ["-b", "-n", "-f", "-o", path]),
    ):
        found = which(tool)
        if not found:
            continue
        fd, temp_name = tempfile.mkstemp(prefix="paiv-shot-", suffix=".png", dir=_temp_dir())
        os.close(fd)
        try:
            os.chmod(temp_name, 0o600)
        except OSError:
            pass
        try:
            completed = _run(runner, [found, *build(temp_name)])
            if completed.returncode != 0:
                failures.append(f"{tool}: {_failure_text(completed)}")
                continue
            data = Path(temp_name).read_bytes()
            if not data:
                failures.append(f"{tool}: produced an empty screenshot")
                continue
            return RawCapture(
                data=data,
                width=0,
                height=0,
                source=tool,
                encoded=True,
            )
        except CaptureError as exc:
            failures.append(f"{tool}: {exc}")
        except OSError as exc:
            failures.append(f"{tool}: {type(exc).__name__}")
        finally:
            try:
                Path(temp_name).unlink()
            except OSError:
                pass

    tried = "; ".join(failures) if failures else "no helper was found"
    raise CaptureError(
        "Screen capture failed on Wayland. Install grim (wlroots desktops), "
        "gnome-screenshot (GNOME) or spectacle (KDE), or use an X11 session. "
        f"Tried: {tried}"
    )


def _run(runner: Callable[..., subprocess.CompletedProcess], command: list[str]) -> subprocess.CompletedProcess:
    try:
        return runner(command, capture_output=True, timeout=SCREENSHOT_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise CaptureError("The screenshot helper took too long to answer.") from None
    except OSError as exc:
        raise CaptureError(
            f"Could not run the screenshot helper ({type(exc).__name__})."
        ) from None


def _failure_text(completed: subprocess.CompletedProcess) -> str:
    raw = getattr(completed, "stderr", b"") or getattr(completed, "stdout", b"")
    if isinstance(raw, bytes):
        text = raw.decode("utf-8", "replace")
    else:
        text = str(raw)
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if lines:
        return lines[-1][:160]
    return f"exit {completed.returncode}"


def _temp_dir() -> Path:
    return paths.ensure_private_dir(paths.runtime_dir())


def cursor_position() -> tuple[int, int] | None:
    """Pointer position without a GUI toolkit, or ``None`` if unavailable."""
    try:
        from pynput.mouse import Controller
    except Exception:
        return None
    try:
        position = Controller().position
        return int(position[0]), int(position[1])
    except Exception:
        return None
