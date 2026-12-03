from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from paiv import capture

MONITORS = [
    {"left": 0, "top": 0, "width": 3000, "height": 1920},  # virtual desktop
    {"left": 0, "top": 0, "width": 1920, "height": 1080},
    {"left": 1920, "top": 0, "width": 1080, "height": 1920},
]


class FakeShot:
    def __init__(self, width: int = 3, height: int = 2) -> None:
        self.size = (width, height)
        self.bgra = bytes([1, 2, 3, 4]) * (width * height)


class FakeGrabber:
    def __init__(self) -> None:
        self.monitors = MONITORS
        self.region = None

    def grab(self, region):
        self.region = region
        return FakeShot()

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


def test_pick_monitor_primary():
    assert capture.pick_monitor(MONITORS, "primary")["width"] == 1920
    assert capture.pick_monitor(MONITORS, "all")["width"] == 3000


def test_pick_monitor_under_cursor():
    picked = capture.pick_monitor(MONITORS, "cursor", (2000, 500))
    assert picked["left"] == 1920
    assert picked["width"] == 1080


def test_pick_monitor_outside_falls_back_to_primary():
    picked = capture.pick_monitor(MONITORS, "cursor", (9999, 9999))
    assert picked["left"] == 0
    assert picked["width"] == 1920
    assert capture.pick_monitor(MONITORS, "cursor", None)["width"] == 1920


def test_pick_monitor_requires_a_monitor():
    with pytest.raises(capture.CaptureError):
        capture.pick_monitor([], "primary")


def test_capture_mss_returns_raw_bgra_and_geometry():
    grabber = FakeGrabber()
    raw = capture.capture_screen(
        "cursor", (2000, 10), backend="mss", mss_factory=lambda: grabber
    )
    assert grabber.region["left"] == 1920
    assert raw.width == 3 and raw.height == 2
    assert raw.left == 1920
    assert raw.encoded is False
    assert raw.source == "mss"
    assert len(raw.data) == 3 * 2 * 4


def test_capture_mss_accepts_an_explicit_region():
    grabber = FakeGrabber()
    raw = capture.capture_screen(
        backend="mss", region=(10, 20, 300, 200), mss_factory=lambda: grabber
    )
    assert grabber.region == {"left": 10, "top": 20, "width": 300, "height": 200}
    assert (raw.left, raw.top) == (10, 20)
    assert raw.encoded is False


@pytest.mark.parametrize("region", [(0, 0, 0, 10), (0, 0, 10, -1), ("a", 1, 2, 3)])
def test_capture_rejects_an_empty_or_invalid_region(region):
    class Grabber(FakeGrabber):
        def grab(self, region):
            raise AssertionError("must not grab an invalid region")

    with pytest.raises(capture.CaptureError):
        capture.capture_screen(backend="mss", region=region, mss_factory=Grabber)


def test_region_capture_is_not_available_on_wayland():
    with pytest.raises(capture.CaptureError, match="Region capture"):
        capture.capture_screen(backend="portal", region=(0, 0, 10, 10))


def test_capture_mss_wraps_backend_errors():
    class Broken:
        def __enter__(self):
            raise RuntimeError("no display")

        def __exit__(self, *_exc):
            return False

    with pytest.raises(capture.CaptureError, match="Could not take a screenshot"):
        capture.capture_screen(backend="mss", mss_factory=Broken)


def test_capture_none_backend():
    with pytest.raises(capture.CaptureError, match="backend"):
        capture.capture_screen(backend="none")


def test_wayland_helper_writes_and_removes_a_private_temp_file(tmp_path, monkeypatch):
    runtime = tmp_path / "run"
    monkeypatch.setattr(capture.paths, "runtime_dir", lambda: runtime)

    def runner(command, capture_output, timeout):
        Path(command[-1]).write_bytes(b"\x89PNG\r\n\x1a\nfake")
        return subprocess.CompletedProcess(command, 0, stdout=b"", stderr=b"")

    def which(name):
        return "/usr/bin/gnome-screenshot" if name == "gnome-screenshot" else None

    raw = capture._capture_external(which=which, runner=runner)
    assert raw.encoded is True
    assert raw.source == "gnome-screenshot"
    assert raw.data.startswith(b"\x89PNG")
    assert list(runtime.glob("paiv-shot-*")) == []


def test_wayland_without_helpers_explains_what_to_install(tmp_path, monkeypatch):
    monkeypatch.setattr(capture.paths, "runtime_dir", lambda: tmp_path / "run")
    with pytest.raises(capture.CaptureError, match="grim"):
        capture._capture_external(which=lambda name: None, runner=subprocess.run)


def test_cursor_position_is_optional(monkeypatch):
    assert capture.cursor_position() is None or isinstance(
        capture.cursor_position(), tuple
    )


def _no_display(*_args, **_kwargs):
    raise capture.CaptureError("no display")


def test_mss_failure_on_linux_falls_back_to_a_helper(monkeypatch):
    monkeypatch.setattr(capture.sys, "platform", "linux")
    monkeypatch.setattr(capture, "_capture_mss", _no_display)
    sentinel = capture.RawCapture(
        data=b"\x89PNG", width=0, height=0, encoded=True, source="gnome-screenshot"
    )
    monkeypatch.setattr(capture, "_capture_external", lambda **_kwargs: sentinel)
    assert capture.capture_screen(backend="mss") is sentinel


def test_mss_failure_does_not_widen_a_region(monkeypatch):
    monkeypatch.setattr(capture.sys, "platform", "linux")
    monkeypatch.setattr(capture, "_capture_mss", _no_display)

    def forbidden(**_kwargs):
        raise AssertionError("a region request must not fall back to a full-screen helper")

    monkeypatch.setattr(capture, "_capture_external", forbidden)
    with pytest.raises(capture.CaptureError, match="no display"):
        capture.capture_screen(backend="mss", region=(0, 0, 10, 10))


def test_failed_helper_fallback_keeps_the_mss_error(monkeypatch):
    monkeypatch.setattr(capture.sys, "platform", "linux")
    monkeypatch.setattr(capture, "_capture_mss", _no_display)

    def broken(**_kwargs):
        raise capture.CaptureError("helpers also failed")

    monkeypatch.setattr(capture, "_capture_external", broken)
    with pytest.raises(capture.CaptureError, match="no display"):
        capture.capture_screen(backend="mss")


def test_injected_mss_factory_disables_the_fallback(monkeypatch):
    monkeypatch.setattr(capture.sys, "platform", "linux")
    monkeypatch.setattr(capture, "_capture_mss", _no_display)

    def forbidden(**_kwargs):
        raise AssertionError("a test harness must keep the plain mss error")

    monkeypatch.setattr(capture, "_capture_external", forbidden)
    with pytest.raises(capture.CaptureError):
        capture.capture_screen(backend="mss", mss_factory=object())
