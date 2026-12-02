from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")

from PySide6.QtGui import QGuiApplication  # noqa: E402

from paiv.config import default_config  # noqa: E402
from paiv.presets import PRESETS  # noqa: E402
from paiv.ui.window import OverlayWindow, shortcut_hint  # noqa: E402


@pytest.fixture
def window(qt_app):
    widget = OverlayWindow(default_config())
    yield widget
    widget.hide()
    widget.deleteLater()


def test_window_uses_configured_size_and_opacity(window):
    cfg = default_config()
    assert window.width() == cfg.ui.width
    # Qt stores window opacity as 8-bit alpha, so 0.97 comes back as 247/255.
    assert window.windowOpacity() == pytest.approx(cfg.ui.opacity, abs=0.01)
    assert shortcut_hint(cfg) == "Ctrl + Alt + Space"


def test_submit_emits_the_trimmed_prompt(window):
    prompts = []
    window.submitted.connect(prompts.append)
    window.show_waiting()
    window._prompt.setText("  what does this error mean?  ")
    window._submit()
    assert prompts == ["what does this error mean?"]


def test_empty_submit_is_not_sent(window):
    prompts = []
    window.submitted.connect(prompts.append)
    window.show_waiting()
    window._prompt.setText("   ")
    window._submit()
    assert prompts == []
    assert window._status.property("state") == "error"


def test_processing_stream_and_finish(window):
    window.show_waiting()
    window.prepare_question("summarise this screen")
    assert window.is_busy()
    assert not window._ask.isEnabled()
    assert not window._answer.isVisible()

    window.show_processing()
    window.append_chunk("Hello ")
    window.append_chunk("world")
    assert window._answer.toPlainText() == "Hello world"
    assert window._copy.isEnabled()

    window.finish_answer(None)
    assert not window.is_busy()
    assert window._ask.isEnabled()
    assert window._status.text().startswith("Done in")


def test_empty_model_answer_is_explained(window):
    window.prepare_question("question")
    window.finish_answer(None)
    assert "returned no text" in window._answer.toPlainText()


def test_error_is_visible_copyable_and_then_reset(window):
    window.prepare_question("question")
    window.show_error("Ollama isn't running. Start it and try again.")
    assert "Ollama isn't running" in window._answer.toPlainText()
    assert window._status.property("state") == "error"
    assert window._copy.isEnabled()

    window.reset()
    assert not window.is_busy()
    assert window._answer.toPlainText() == ""
    assert not window._answer.isVisible()
    assert not window._copy.isEnabled()
    assert window._ask.isEnabled()


def test_copy_puts_the_answer_on_the_clipboard(window):
    window.prepare_question("question")
    window.append_chunk("the answer")
    window.finish_answer(None)
    window._copy_answer()
    assert QGuiApplication.clipboard().text() == "the answer"
    assert "Copied" in window._status.text()


def test_cancel_signal(window):
    seen = []
    window.cancelled.connect(lambda: seen.append(True))
    window._request_cancel()
    assert seen == [True]


def test_followup_ready_state_and_markdown(window):
    window.show_waiting()
    window.prepare_question("first question")
    window.show_processing()
    window.append_chunk("**bold** and `code`")
    window.finish_answer(None, can_follow_up=True)

    assert "bold" in window._answer.toPlainText()
    assert window._prompt.text() == ""
    assert "follow-up" in window._prompt.placeholderText().lower()
    assert not window.is_busy()


def test_prepare_followup_keeps_the_answer_and_adds_a_turn(window):
    window.show_waiting()
    window.prepare_question("first")
    window.append_chunk("one")
    window.finish_answer(None, can_follow_up=True)

    window.prepare_followup("second")

    assert window.is_busy()
    assert "one" in window._answer_text
    assert "**You:** second" in window._answer_text
    assert "one" in window._answer.toPlainText()


def test_preset_buttons_fill_the_prompt(window):
    window.show_waiting()
    window._preset_buttons[0].click()
    assert window._prompt.text() == PRESETS[0].prompt


def test_region_button_and_hint(window):
    requested = []
    window.region_requested.connect(lambda: requested.append(True))
    window.show_waiting()
    window.begin_region_hint(640, 480)

    assert window._region_label.isHidden() is False
    assert "640 × 480" in window._region_label.text()

    window._region_button.click()
    assert requested == [True]


def test_retry_appears_after_an_error_and_emits(window):
    retried = []
    window.retry_requested.connect(lambda: retried.append(True))
    window.show_waiting()
    assert window._retry.isHidden()

    window.prepare_question("question")
    window.show_error("Ollama is down")

    assert not window._retry.isHidden()
    window._retry.click()
    assert retried == [True]


def test_done_state_keeps_the_counter_beside_the_prompt(window):
    window.show_waiting()
    window.prepare_question("question")
    window.append_chunk("answer")
    window.finish_answer(None, followups_left=3, tokens_left=2_350)

    assert not window._counter.isHidden()
    assert window._counter.text() == "3 left · 2,350 tok"
    assert window._counter.property("state") == "normal"
    window._prompt.setText("typing a follow-up")
    assert window._counter.isVisible()

    window.prepare_followup("typing a follow-up")
    assert window._counter.isHidden()

    window.append_chunk("answer")
    window.finish_answer(
        None, followups_left=1, tokens_left=700, budget_low=True
    )
    assert window._counter.text() == "1 left · 700 tok"
    assert window._counter.property("state") == "low"
    assert not window._counter.isHidden()


def test_context_full_state_is_visible_and_blocks_another_turn(window):
    window.show_waiting()
    window.prepare_question("question")
    window.append_chunk("answer")
    window.finish_answer(None, context_full=True, followups_left=0)

    assert window.context_full()
    assert window._prompt.isReadOnly()
    assert "context full" in window._prompt.placeholderText().lower()
    assert "context full" in window._status.text().lower()
    assert "left" not in window._status.text().lower()
    assert not window._ask.isEnabled()
    assert not window._preset_buttons[0].isEnabled()
    assert window._region_button.isEnabled()
    assert window._clear.isEnabled()
    assert window._counter.isHidden()

    window.reset()
    assert not window.context_full()
    assert window._ask.isEnabled()
    assert not window._prompt.isReadOnly()


def test_clear_emits_context_cleared(window):
    cleared = []
    window.context_cleared.connect(lambda: cleared.append(True))
    window.show_waiting()
    window._clear_context()
    assert cleared == [True]
