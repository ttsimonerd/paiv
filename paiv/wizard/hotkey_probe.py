"""Standalone hotkey listener probe, run inside paiv's virtual environment.

pynput is only installed in the venv, so the wizard starts this module as a
subprocess. It prints one machine-readable marker line and exits:

``PAIV_PROBE_MATCHED``       (0) the shortcut reached the listener
``PAIV_PROBE_TIMEOUT``       (2) nothing arrived in time
``PAIV_PROBE_UNAVAILABLE``   (3) pynput or the display is unavailable
``PAIV_PROBE_ERROR``         (4) the shortcut string was rejected

``--self-test`` presses the shortcut through XTEST itself. That verifies the
listener wiring on a machine that no human is sitting at; it does not prove
that a physical keyboard reaches paiv.
"""

from __future__ import annotations

import argparse
import sys
import threading
import time

from ..hotkey import HotkeyError, Shortcut, ShortcutMatcher, parse_shortcut


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="paiv.wizard.hotkey_probe")
    parser.add_argument("shortcut")
    parser.add_argument("--timeout", type=float, default=20.0)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)

    try:
        shortcut = parse_shortcut(args.shortcut)
    except HotkeyError as exc:
        print(f"PAIV_PROBE_ERROR {exc}", flush=True)
        return 4

    try:
        from pynput import keyboard
    except Exception as exc:  # import can fail on a headless machine
        print(f"PAIV_PROBE_UNAVAILABLE pynput could not be imported ({type(exc).__name__})", flush=True)
        return 3

    matcher = ShortcutMatcher(shortcut)
    matched = threading.Event()
    finished = threading.Event()

    def token_for(key) -> str | None:
        return _token_for(key, keyboard)

    def on_press(key) -> bool | None:
        token = token_for(key)
        if token is not None and matcher.press(token):
            matched.set()
            finished.set()
            return False
        return None

    def on_release(key) -> None:
        token = token_for(key)
        if token is not None:
            matcher.release(token)

    try:
        listener = keyboard.Listener(on_press=on_press, on_release=on_release)
        listener.start()
        listener.wait()
    except Exception as exc:  # no X display, no permission, unsupported backend
        print(f"PAIV_PROBE_UNAVAILABLE the keyboard listener did not start ({type(exc).__name__})", flush=True)
        return 3

    print(f"PAIV_PROBE_READY {shortcut.canonical}", flush=True)
    try:
        if args.self_test:
            _inject_shortcut(keyboard, shortcut)
        finished.wait(timeout=max(1.0, args.timeout))
    finally:
        listener.stop()
        join = getattr(listener, "join", None)
        if join is not None:
            join(timeout=2.0)

    if matched.is_set():
        print("PAIV_PROBE_MATCHED", flush=True)
        return 0
    print("PAIV_PROBE_TIMEOUT", flush=True)
    return 2


def _token_for(key, keyboard) -> str | None:
    special = {
        keyboard.Key.ctrl: "<ctrl>",
        keyboard.Key.ctrl_l: "<ctrl>",
        keyboard.Key.ctrl_r: "<ctrl>",
        keyboard.Key.alt: "<alt>",
        keyboard.Key.alt_l: "<alt>",
        keyboard.Key.alt_r: "<alt>",
        keyboard.Key.shift: "<shift>",
        keyboard.Key.shift_l: "<shift>",
        keyboard.Key.shift_r: "<shift>",
        keyboard.Key.cmd: "<cmd>",
        keyboard.Key.cmd_l: "<cmd>",
        keyboard.Key.cmd_r: "<cmd>",
        keyboard.Key.space: "<space>",
        keyboard.Key.enter: "<enter>",
        keyboard.Key.tab: "<tab>",
        keyboard.Key.esc: "<esc>",
        keyboard.Key.backspace: "<backspace>",
        keyboard.Key.delete: "<delete>",
        keyboard.Key.insert: "<insert>",
        keyboard.Key.home: "<home>",
        keyboard.Key.end: "<end>",
        keyboard.Key.page_up: "<page_up>",
        keyboard.Key.page_down: "<page_down>",
        keyboard.Key.up: "<up>",
        keyboard.Key.down: "<down>",
        keyboard.Key.left: "<left>",
        keyboard.Key.right: "<right>",
    }
    try:
        token = special.get(key)
    except TypeError:
        token = None
    if token is not None:
        return token

    char = getattr(key, "char", None)
    if isinstance(char, str) and len(char) == 1 and char.isprintable() and not char.isspace():
        return char.lower()
    # AltGr is deliberately ignored: some layouts report it as a modifier and
    # matching it would trigger the shortcut while typing accented characters.
    return None


def _inject_shortcut(keyboard, shortcut: Shortcut) -> None:
    def press_later() -> None:
        time.sleep(0.3)
        controller = keyboard.Controller()
        keys = [_pynput_key(keyboard, token) for token in (*shortcut.modifiers, shortcut.key)]
        try:
            for key in keys:
                controller.press(key)
                time.sleep(0.03)
        finally:
            for key in reversed(keys):
                controller.release(key)
                time.sleep(0.02)

    threading.Thread(target=press_later, daemon=True).start()


def _pynput_key(keyboard, token: str):
    named = {
        "<ctrl>": keyboard.Key.ctrl,
        "<alt>": keyboard.Key.alt,
        "<shift>": keyboard.Key.shift,
        "<cmd>": keyboard.Key.cmd,
        "<space>": keyboard.Key.space,
        "<enter>": keyboard.Key.enter,
        "<tab>": keyboard.Key.tab,
        "<esc>": keyboard.Key.esc,
        "<backspace>": keyboard.Key.backspace,
        "<delete>": keyboard.Key.delete,
        "<insert>": keyboard.Key.insert,
        "<home>": keyboard.Key.home,
        "<end>": keyboard.Key.end,
        "<page_up>": keyboard.Key.page_up,
        "<page_down>": keyboard.Key.page_down,
        "<up>": keyboard.Key.up,
        "<down>": keyboard.Key.down,
        "<left>": keyboard.Key.left,
        "<right>": keyboard.Key.right,
    }
    if token in named:
        return named[token]
    if token.startswith("<f") and token.endswith(">"):
        return getattr(keyboard.Key, token[1:-1])
    return token


if __name__ == "__main__":
    sys.exit(main())
