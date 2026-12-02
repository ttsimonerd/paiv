"""Shortcut strings: parsing, normalisation and matching.

Users type shortcuts as ``ctrl+alt+space`` while pynput expects
``<ctrl>+<alt>+space``. This module is the single place that converts between
the two, rejects shortcuts that cannot work, and decides when a set of
currently pressed keys means "the shortcut was pressed". The matching logic is
pure Python so it can be tested without a desktop; the wizard's probe script
feeds it real keys.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from . import logging_setup

MODIFIER_ORDER = ("<ctrl>", "<alt>", "<shift>", "<cmd>")

_MODIFIER_ALIASES = {
    "ctrl": "<ctrl>",
    "control": "<ctrl>",
    "alt": "<alt>",
    "option": "<alt>",
    "opt": "<alt>",
    "shift": "<shift>",
    "cmd": "<cmd>",
    "command": "<cmd>",
    "super": "<cmd>",
    "win": "<cmd>",
    "windows": "<cmd>",
    "meta": "<cmd>",
}

#: Friendly spelling for the same tokens shown in the UI.
_DISPLAY = {
    "<ctrl>": "Ctrl",
    "<alt>": "Alt",
    "<shift>": "Shift",
    "<cmd>": "Super",
    "<space>": "Space",
    "<enter>": "Enter",
    "<tab>": "Tab",
    "<esc>": "Esc",
    "<backspace>": "Backspace",
    "<delete>": "Delete",
    "<insert>": "Insert",
    "<home>": "Home",
    "<end>": "End",
    "<page_up>": "Page Up",
    "<page_down>": "Page Down",
    "<up>": "Up",
    "<down>": "Down",
    "<left>": "Left",
    "<right>": "Right",
}

_NAMED_KEYS = {
    "space": "<space>",
    "enter": "<enter>",
    "return": "<enter>",
    "tab": "<tab>",
    "esc": "<esc>",
    "escape": "<esc>",
    "backspace": "<backspace>",
    "delete": "<delete>",
    "del": "<delete>",
    "insert": "<insert>",
    "ins": "<insert>",
    "home": "<home>",
    "end": "<end>",
    "pageup": "<page_up>",
    "page_up": "<page_up>",
    "pagedown": "<page_down>",
    "page_down": "<page_down>",
    "up": "<up>",
    "down": "<down>",
    "left": "<left>",
    "right": "<right>",
}
_NAMED_KEYS.update({f"f{number}": f"<f{number}>" for number in range(1, 25)})


class HotkeyError(ValueError):
    """A shortcut string is empty, incomplete or cannot be used."""


class HotkeyListenerError(RuntimeError):
    """The global shortcut listener could not be started."""


@dataclass(frozen=True)
class Shortcut:
    modifiers: tuple[str, ...]
    key: str
    canonical: str

    @property
    def required(self) -> frozenset[str]:
        return frozenset((*self.modifiers, self.key))

    @property
    def display(self) -> str:
        names = [_DISPLAY.get(token, token) for token in (*self.modifiers, self.key)]
        return " + ".join(names)

    def matches(self, pressed: frozenset[str] | set[str]) -> bool:
        """True when every key of the shortcut is currently held down."""
        return self.required <= set(pressed)


def parse_shortcut(text: object) -> Shortcut:
    """Normalise user input to pynput syntax, raising ``HotkeyError``."""
    if not isinstance(text, str) or not text.strip():
        raise HotkeyError("Type a shortcut such as ctrl+alt+space.")
    raw_parts = [part.strip().lower() for part in text.strip().split("+")]
    if any(not part for part in raw_parts):
        raise HotkeyError("A shortcut cannot contain an empty key. Try ctrl+alt+k.")
    if len(raw_parts) < 2:
        raise HotkeyError("A shortcut needs a modifier plus a key, e.g. ctrl+alt+space.")

    modifiers: list[str] = []
    keys: list[str] = []
    for part in raw_parts:
        token = _MODIFIER_ALIASES.get(_bare(part))
        if token is not None:
            if token not in modifiers:
                modifiers.append(token)
            continue
        keys.append(_normal_key(part))

    if not modifiers:
        raise HotkeyError("Include at least one modifier: ctrl, alt, shift or super.")
    if not keys:
        raise HotkeyError("Add a key after the modifiers, e.g. ctrl+alt+space.")
    if len(keys) > 1:
        raise HotkeyError("Use exactly one non-modifier key, e.g. ctrl+alt+k.")
    if len(modifiers) > 4:
        raise HotkeyError("That is too many modifiers.")

    key = keys[0]
    _reject_reserved(modifiers, key)

    ordered = tuple(token for token in MODIFIER_ORDER if token in modifiers)
    canonical = "+".join((*ordered, key))
    return Shortcut(modifiers=ordered, key=key, canonical=canonical)


def normalize_shortcut(text: object) -> str:
    return parse_shortcut(text).canonical


def describe_shortcut(text: object) -> str:
    """Human wording for a shortcut, tolerant of already-broken config values."""
    if isinstance(text, Shortcut):
        return text.display
    try:
        return parse_shortcut(text).display
    except HotkeyError:
        return str(text)


def _bare(part: str) -> str:
    """Accepts both ``ctrl`` and pynput's ``<ctrl>`` spelling."""
    if part.startswith("<") and part.endswith(">") and len(part) > 2:
        return part[1:-1]
    return part


def _normal_key(part: str) -> str:
    bare = _bare(part)
    named = _NAMED_KEYS.get(bare)
    if named is not None:
        return named
    if len(bare) == 1 and bare.isprintable() and not bare.isspace():
        return bare
    if bare.startswith("f") and bare[1:].isdigit() and 1 <= int(bare[1:]) <= 24:
        return f"<f{int(bare[1:])}>"
    raise HotkeyError(f"{part!r} is not a key paiv can bind. Try a letter, digit or F-key.")


def _reject_reserved(modifiers: list[str], key: str) -> None:
    has_ctrl_alt = "<ctrl>" in modifiers and "<alt>" in modifiers
    if has_ctrl_alt and key == "<delete>":
        raise HotkeyError("Ctrl+Alt+Delete is reserved by the operating system; pick another shortcut.")
    if has_ctrl_alt and key.startswith("<f") and key[2:-1].isdigit():
        number = int(key[2:-1])
        if 1 <= number <= 12:
            raise HotkeyError(
                f"Ctrl+Alt+F{number} switches Linux virtual terminals; pick another shortcut."
            )


@dataclass
class ShortcutMatcher:
    """Track held keys and report the moment the shortcut is complete."""

    shortcut: Shortcut
    pressed: set[str] = field(default_factory=set, repr=False)

    def press(self, token: str) -> bool:
        self.pressed.add(token)
        return self.shortcut.matches(self.pressed)

    def release(self, token: str) -> None:
        self.pressed.discard(token)

    def reset(self) -> None:
        self.pressed.clear()


class HotkeyListener:
    """Global shortcut listener backed by pynput.

    pynput is imported lazily: the wizard and `paiv config` run in interpreters
    that do not have it installed, and tests inject a fake keyboard module.
    """

    def __init__(
        self,
        shortcut: str | Shortcut,
        on_trigger: Callable[[], None],
        *,
        keyboard_module=None,
    ) -> None:
        self.shortcut = shortcut if isinstance(shortcut, Shortcut) else parse_shortcut(shortcut)
        self._on_trigger = on_trigger
        self._keyboard_module = keyboard_module
        self._listener = None

    @property
    def running(self) -> bool:
        return self._listener is not None

    def start(self) -> None:
        if self._listener is not None:
            return
        keyboard = self._keyboard_module
        if keyboard is None:
            try:
                from pynput import keyboard as imported  # noqa: F401
            except Exception as exc:
                raise HotkeyListenerError(
                    f"pynput is not available ({type(exc).__name__})"
                ) from None
            keyboard = imported
        try:
            listener = keyboard.GlobalHotKeys({self.shortcut.canonical: self._fire})
            listener.start()
        except Exception as exc:
            raise HotkeyListenerError(
                f"the shortcut could not be registered ({type(exc).__name__})"
            ) from None
        self._listener = listener

    def _fire(self) -> None:
        try:
            self._on_trigger()
        except Exception as exc:  # never kill pynput's listener thread
            logging_setup.log_error("hotkey.callback.error", exc)

    def stop(self) -> None:
        listener, self._listener = self._listener, None
        if listener is None:
            return
        try:
            listener.stop()
        except Exception:
            pass
        join = getattr(listener, "join", None)
        if join is not None:
            try:
                join(timeout=1.0)
            except TypeError:
                join()
