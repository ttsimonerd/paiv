from __future__ import annotations

import pytest

from paiv import hotkey


class FakeListener:
    def __init__(self, mapping) -> None:
        self.mapping = mapping
        self.started = False
        self.stopped = False
        self.joined = None

    def start(self) -> None:
        self.started = True

    def stop(self) -> None:
        self.stopped = True

    def join(self, timeout=None) -> None:
        self.joined = timeout


class FakeKeyboard:
    def __init__(self) -> None:
        self.listeners: list[FakeListener] = []

    def GlobalHotKeys(self, mapping):
        listener = FakeListener(mapping)
        self.listeners.append(listener)
        return listener


def test_listener_registers_the_canonical_shortcut_and_fires():
    keyboard = FakeKeyboard()
    fired = []
    listener = hotkey.HotkeyListener("ctrl+alt+k", lambda: fired.append(True), keyboard_module=keyboard)
    listener.start()

    assert listener.running
    assert keyboard.listeners[0].started
    assert list(keyboard.listeners[0].mapping) == ["<ctrl>+<alt>+k"]
    keyboard.listeners[0].mapping["<ctrl>+<alt>+k"]()
    assert fired == [True]

    listener.stop()
    assert not listener.running
    assert keyboard.listeners[0].stopped
    assert keyboard.listeners[0].joined == 1.0


def test_callback_errors_do_not_escape():
    keyboard = FakeKeyboard()

    def boom():
        raise RuntimeError("boom")

    listener = hotkey.HotkeyListener("ctrl+alt+k", boom, keyboard_module=keyboard)
    listener.start()
    keyboard.listeners[0].mapping["<ctrl>+<alt>+k"]()  # must not raise


def test_invalid_shortcut_is_rejected_before_starting():
    with pytest.raises(hotkey.HotkeyError):
        hotkey.HotkeyListener("k", lambda: None, keyboard_module=FakeKeyboard())


def test_registration_failure_is_explained():
    class BrokenKeyboard:
        def GlobalHotKeys(self, mapping):
            raise RuntimeError("grab failed")

    listener = hotkey.HotkeyListener("ctrl+alt+k", lambda: None, keyboard_module=BrokenKeyboard())
    with pytest.raises(hotkey.HotkeyListenerError, match="could not be registered"):
        listener.start()
    assert not listener.running
