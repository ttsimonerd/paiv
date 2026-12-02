from __future__ import annotations

import pytest

from paiv.hotkey import HotkeyError, ShortcutMatcher, describe_shortcut, normalize_shortcut, parse_shortcut


@pytest.mark.parametrize(
    ("typed", "canonical"),
    [
        ("ctrl+alt+space", "<ctrl>+<alt>+<space>"),
        ("<ctrl>+<alt>+space", "<ctrl>+<alt>+<space>"),
        ("Control + Alt + K", "<ctrl>+<alt>+k"),
        ("shift+ctrl+alt+k", "<ctrl>+<alt>+<shift>+k"),
        ("cmd+k", "<cmd>+k"),
        ("super+k", "<cmd>+k"),
        ("win+shift+s", "<shift>+<cmd>+s"),
        ("ctrl+shift+f5", "<ctrl>+<shift>+<f5>"),
        ("ctrl+alt+pageup", "<ctrl>+<alt>+<page_up>"),
        ("ctrl+alt+<space>", "<ctrl>+<alt>+<space>"),
        ("ctrl+ctrl+k", "<ctrl>+k"),
        ("alt+1", "<alt>+1"),
    ],
)
def test_normalise(typed, canonical):
    assert normalize_shortcut(typed) == canonical


@pytest.mark.parametrize(
    ("typed", "shown"),
    [
        ("ctrl+alt+space", "Ctrl + Alt + Space"),
        ("<ctrl>+<alt>+space", "Ctrl + Alt + Space"),
        ("shift+super+s", "Shift + Super + s"),
        ("ctrl+alt+pageup", "Ctrl + Alt + Page Up"),
    ],
)
def test_describe(typed, shown):
    assert describe_shortcut(typed) == shown


@pytest.mark.parametrize(
    "typed",
    [
        "",
        "   ",
        "space",
        "ctrl",
        "ctrl+alt",
        "ctrl+alt+k+j",
        "ctrl+bogus",
        "ctrl+<bogus>",
        "ctrl++k",
        None,
        123,
    ],
)
def test_rejects_bad_shortcuts(typed):
    with pytest.raises(HotkeyError):
        normalize_shortcut(typed)


def test_rejects_reserved_system_shortcuts():
    with pytest.raises(HotkeyError, match="reserved"):
        normalize_shortcut("ctrl+alt+delete")
    with pytest.raises(HotkeyError, match="virtual terminals"):
        normalize_shortcut("ctrl+alt+f2")


def test_describe_never_raises_for_broken_config():
    assert describe_shortcut("nonsense") == "nonsense"


def test_matcher_requires_every_key():
    matcher = ShortcutMatcher(parse_shortcut("ctrl+alt+space"))
    assert matcher.press("<ctrl>") is False
    assert matcher.press("<alt>") is False
    assert matcher.press("<space>") is True


def test_matcher_can_retrigger_after_release():
    matcher = ShortcutMatcher(parse_shortcut("ctrl+alt+k"))
    assert matcher.press("<ctrl>") is False
    assert matcher.press("<alt>") is False
    assert matcher.press("k") is True
    matcher.release("k")
    assert matcher.press("k") is True


def test_matcher_reset_clears_state():
    matcher = ShortcutMatcher(parse_shortcut("ctrl+alt+k"))
    matcher.press("<ctrl>")
    matcher.press("<alt>")
    matcher.reset()
    assert matcher.press("k") is False
