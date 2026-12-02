from __future__ import annotations

import io

import pytest

from paiv.ollama_client import PullProgress
from paiv.wizard import ui


class TtyBuffer(io.StringIO):
    def isatty(self) -> bool:
        return True


def scripted(answers):
    iterator = iter(answers)

    def read(_prompt: str) -> str:
        try:
            return next(iterator)
        except StopIteration:
            raise EOFError from None

    return read


def make(answers=(), *, interactive=True, writer=None):
    return ui.Prompter(
        input_fn=scripted(answers),
        writer=writer if writer is not None else io.StringIO(),
        color=False,
        interactive=interactive,
    )


def test_supports_color_respects_tty_and_no_color(monkeypatch):
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.delenv("FORCE_COLOR", raising=False)
    assert ui.supports_color(TtyBuffer()) is True
    assert ui.supports_color(io.StringIO()) is False

    monkeypatch.setenv("NO_COLOR", "1")
    assert ui.supports_color(TtyBuffer()) is False

    monkeypatch.delenv("NO_COLOR")
    monkeypatch.setenv("FORCE_COLOR", "1")
    assert ui.supports_color(io.StringIO()) is True


def test_title_rule_is_ascii_safe():
    writer = io.StringIO()
    prompter = make(interactive=False, writer=writer)
    prompter.title("paiv setup")
    writer.getvalue().encode("cp1252")  # must not raise UnicodeEncodeError


def test_plain_output_has_no_escape_codes():
    writer = io.StringIO()
    prompter = make(interactive=False, writer=writer)
    prompter.title("Hello")
    prompter.ok("done")
    prompter.warn("careful")
    prompter.fail("broken")
    assert "\033" not in writer.getvalue()
    assert "done" in writer.getvalue()


def test_ask_uses_default_on_empty_answer():
    assert make([""]).ask("Model", default="qwen3") == "qwen3"


def test_ask_retries_until_valid():
    writer = io.StringIO()
    prompter = make(["nope", "42"], writer=writer)
    answer = prompter.ask("Number", validate=lambda value: None if value.isdigit() else "digits only")
    assert answer == "42"
    assert "digits only" in writer.getvalue()


def test_ask_gives_up_after_attempts():
    prompter = make(["a", "b", "c"])
    with pytest.raises(ui.PrompterError):
        prompter.ask("Number", validate=lambda value: "digits only")


def test_unattended_ask_requires_a_default():
    prompter = make(interactive=False)
    with pytest.raises(ui.PrompterError):
        prompter.ask("Anything?")
    assert prompter.ask("Model", default="qwen3") == "qwen3"


@pytest.mark.parametrize(
    ("answers", "default", "expected"),
    [
        ([""], True, True),
        ([""], False, False),
        (["y"], False, True),
        (["yes"], False, True),
        (["n"], True, False),
        (["NO"], True, False),
        (["maybe", "y"], True, True),
    ],
)
def test_ask_yes_no(answers, default, expected):
    assert make(answers).ask_yes_no("Continue?", default=default) is expected


def test_ask_yes_no_unattended_uses_default():
    prompter = make(interactive=False)
    assert prompter.ask_yes_no("Continue?", default=False) is False


def test_choose_by_number_label_and_value():
    choices = [ui.Choice("alpha", "First"), ui.Choice("beta", "Second")]
    assert make(["2"]).choose("Pick", choices).value == "beta"
    assert make(["First"]).choose("Pick", choices).value == "alpha"
    assert make(["beta"]).choose("Pick", choices).value == "beta"


def test_choose_enter_uses_default():
    choices = [ui.Choice("alpha", "First"), ui.Choice("beta", "Second")]
    assert make([""]).choose("Pick", choices, default=1).value == "beta"


def test_choose_reprompts_on_garbage():
    writer = io.StringIO()
    choices = [ui.Choice("alpha", "First"), ui.Choice("beta", "Second")]
    prompter = make(["9", "1"], writer=writer)
    assert prompter.choose("Pick", choices, default=1).value == "alpha"
    assert "Choose a number between 1 and 2" in writer.getvalue()


def test_choose_unattended_returns_default_and_still_lists_options():
    writer = io.StringIO()
    prompter = make(interactive=False, writer=writer)
    choices = [ui.Choice("alpha", "First"), ui.Choice("beta", "Second", detail="details")]
    assert prompter.choose("Pick", choices, default=1).value == "beta"
    assert "1. First" in writer.getvalue()
    assert "2. Second" in writer.getvalue()
    assert "recommended" in writer.getvalue()


def test_choose_without_options_is_an_error():
    with pytest.raises(ui.PrompterError):
        make([]).choose("Pick", [])


@pytest.mark.parametrize(
    ("fraction", "filled"),
    [(0.0, 0), (0.5, 12), (1.0, 24), (-3.0, 0), (5.0, 24)],
)
def test_render_bar(fraction, filled):
    bar = ui.render_bar(fraction, width=24)
    assert bar == "[" + "#" * filled + "-" * (24 - filled) + "]"


def test_render_bar_unknown_fraction_is_blank():
    assert ui.render_bar(None, width=8) == "[" + " " * 8 + "]"


@pytest.mark.parametrize(
    ("value", "shown"),
    [
        (0, "0 B"),
        (1023, "1023 B"),
        (1024, "1 KB"),
        (int(1.5 * 1024**2), "1.5 MB"),
        (int(3.3 * 1024**3), "3.3 GB"),
        (None, "?"),
    ],
)
def test_format_size(value, shown):
    assert ui.format_size(value) == shown


@pytest.mark.parametrize(
    ("seconds", "shown"),
    [(0, "0s"), (45, "45s"), (90, "1m 30s"), (3661, "1h 01m")],
)
def test_format_duration(seconds, shown):
    assert ui.format_duration(seconds) == shown


def test_pull_tracker_aggregates_layers_monotonically():
    tracker = ui.PullTracker()
    assert tracker.update(PullProgress(status="pulling manifest")) is None
    assert tracker.detail() == "pulling manifest"

    first = tracker.update(PullProgress(status="pulling", completed=10, total=100, digest="a"))
    second = tracker.update(PullProgress(status="pulling", completed=0, total=100, digest="b"))
    assert first == pytest.approx(0.1)
    assert second == pytest.approx(0.05)

    third = tracker.update(PullProgress(status="pulling", completed=100, total=100, digest="a"))
    assert third == pytest.approx(0.5)
    fourth = tracker.update(PullProgress(status="pulling", completed=50, total=100, digest="b"))
    assert fourth == pytest.approx(0.75)
    assert tracker.detail() == "150 B / 200 B"


def test_progress_line_without_terminal_prints_only_final_state():
    writer = io.StringIO()
    prompter = make(interactive=False, writer=writer)
    line = ui.ProgressLine(prompter, "Downloading", min_interval=0, clock=lambda: 0.0)
    line.update(0.5, "1 / 2 GB")
    line.finish("complete")
    output = writer.getvalue()
    assert "Downloading done" in output
    assert "complete" in output
    assert "#" not in output


def test_progress_line_rewrites_in_place_on_a_terminal():
    writer = TtyBuffer()
    prompter = ui.Prompter(input_fn=scripted([]), writer=writer, color=True, interactive=True)
    now = [0.0]
    line = ui.ProgressLine(prompter, "Downloading", min_interval=0, clock=lambda: now[0])
    line.update(0.5, "1 / 2 GB")
    now[0] = 2.0
    line.finish("complete")
    output = writer.getvalue()
    assert "\r" in output
    assert "%" in output
    assert "done in 2s" in output
