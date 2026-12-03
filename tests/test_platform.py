from __future__ import annotations

import os

import pytest

from paiv import platform as paiv_platform


def test_linux_x11_detected_from_display():
    environment = paiv_platform.detect_environment({"DISPLAY": ":0"}, "linux")
    assert environment.os_name == "linux"
    assert environment.session_type == "x11"
    assert environment.capture_backend == "mss"
    assert environment.supports_global_hotkey is True
    assert environment.display == ":0"
    assert environment.notes == ()


def test_linux_wayland_detected_from_wayland_display():
    environment = paiv_platform.detect_environment({"WAYLAND_DISPLAY": "wayland-0"}, "linux")
    assert environment.session_type == "wayland"
    assert environment.capture_backend == "portal"
    assert environment.supports_global_hotkey is False
    assert environment.needs_portal_capture is True
    assert any("hotkey" in note for note in environment.notes)
    assert any("portal" in note for note in environment.notes)


def test_linux_wayland_wins_over_xwayland_display():
    environment = paiv_platform.detect_environment(
        {"XDG_SESSION_TYPE": "wayland", "DISPLAY": ":1"}, "linux"
    )
    assert environment.session_type == "wayland"


def test_linux_x11_detected_from_session_type_only():
    environment = paiv_platform.detect_environment({"XDG_SESSION_TYPE": "x11"}, "linux")
    assert environment.session_type == "x11"
    assert environment.supports_global_hotkey is True


def test_linux_headless():
    environment = paiv_platform.detect_environment({}, "linux")
    assert environment.session_type == "headless"
    assert environment.capture_backend == "none"
    assert environment.supports_global_hotkey is False
    assert environment.display is None
    assert any("No graphical session" in note for note in environment.notes)


def test_windows_environment():
    environment = paiv_platform.detect_environment({}, "win32")
    assert environment.os_name == "windows"
    assert environment.session_type == "windows"
    assert environment.capture_backend == "mss"
    assert environment.supports_global_hotkey is True


def test_macos_is_flagged_unsupported_for_hotkeys():
    environment = paiv_platform.detect_environment({}, "darwin")
    assert environment.os_name == "macos"
    assert environment.session_type == "aqua"
    assert environment.supports_global_hotkey is False
    assert environment.notes


def test_unknown_platform():
    environment = paiv_platform.detect_environment({}, "freebsd")
    assert environment.os_name == "other"
    assert environment.capture_backend == "none"


def test_total_ram_is_plausible_on_this_machine():
    environment = paiv_platform.detect_environment({}, "linux")
    assert environment.total_ram_gb is not None
    assert 0.5 < environment.total_ram_gb < 4096


def test_monitor_backend_that_cannot_enumerate_raises():
    with pytest.raises(paiv_platform.PlatformError, match="portal"):
        paiv_platform.list_monitors("portal")


def test_list_monitors_on_this_display():
    pytest.importorskip("mss")
    if not os.environ.get("DISPLAY"):
        pytest.skip("no X11 display available")
    monitors = paiv_platform.list_monitors("mss")
    assert monitors, "expected at least one monitor"
    for monitor in monitors:
        assert monitor.width > 0
        assert monitor.height > 0
        assert monitor.index >= 1
        assert "x" in monitor.geometry


def test_ollama_signed_in_finds_a_home_key(tmp_path, monkeypatch):
    monkeypatch.setattr(paiv_platform.sys, "platform", "linux")
    key = tmp_path / ".ollama" / "id_ed25519.pub"
    key.parent.mkdir()
    key.write_text("ssh-ed25519 AAAA fake", encoding="utf-8")
    assert paiv_platform.ollama_signed_in({"HOME": str(tmp_path)}) is True


def test_ollama_signed_in_reports_a_missing_key(tmp_path, monkeypatch):
    monkeypatch.setattr(paiv_platform.sys, "platform", "darwin")
    assert paiv_platform.ollama_signed_in({"HOME": str(tmp_path)}) is False


def test_ollama_signed_in_is_unknown_without_a_home(monkeypatch):
    monkeypatch.setattr(paiv_platform.sys, "platform", "darwin")
    assert paiv_platform.ollama_signed_in({}) is None
