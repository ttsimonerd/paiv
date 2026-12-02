from __future__ import annotations

import pytest

from paiv.conversation import Conversation, MAX_FOLLOWUPS


def test_first_turn_carries_the_image_and_records_the_answer():
    conversation = Conversation.start("qwen3-vl:2b-instruct", "What is this?", b"png-bytes")

    assert conversation.has_image
    assert conversation.messages == [
        {"role": "user", "content": "What is this?", "images": [b"png-bytes"]}
    ]
    conversation.accept_first_answer("A screenshot.")
    assert conversation.messages[-1] == {"role": "assistant", "content": "A screenshot."}


def test_followup_reuses_history_and_does_not_resend_the_image():
    conversation = Conversation.start("m", "first", b"image")
    conversation.accept_first_answer("one")

    messages = conversation.followup_messages("second")

    assert len(messages) == 3
    assert messages[0]["images"] == [b"image"]
    assert messages[-1] == {"role": "user", "content": "second"}
    assert "images" not in messages[-1]

    conversation.accept_followup_answer("two")
    assert conversation.pending is None
    assert conversation.messages[-2:] == [
        {"role": "user", "content": "second"},
        {"role": "assistant", "content": "two"},
    ]


def test_only_one_followup_can_be_in_flight():
    conversation = Conversation.start("m", "first", b"image")
    conversation.accept_first_answer("one")
    conversation.followup_messages("second")

    with pytest.raises(RuntimeError):
        conversation.followup_messages("third")


def test_cancel_forgets_the_pending_turn():
    conversation = Conversation.start("m", "first", b"image")
    conversation.accept_first_answer("one")
    conversation.followup_messages("second")

    conversation.cancel()

    assert conversation.pending is None
    assert len(conversation.messages) == 2


def test_followup_budget_ends_a_long_conversation():
    conversation = Conversation.start("m", "first", b"image")
    conversation.accept_first_answer("one")
    assert conversation.followups_left == MAX_FOLLOWUPS

    for index in range(MAX_FOLLOWUPS - 1):
        conversation.followup_messages(f"question {index}")
        conversation.accept_followup_answer("answer")
    assert not conversation.is_full

    conversation.followup_messages("last")
    conversation.accept_followup_answer("answer")

    assert conversation.followup_count == MAX_FOLLOWUPS
    assert conversation.followups_left == 0
    assert conversation.is_full
    with pytest.raises(RuntimeError):
        conversation.followup_messages("one too many")


def test_custom_budget_is_used_for_the_conversation():
    conversation = Conversation.start(
        "m",
        "first",
        b"image",
        max_followups=1,
        max_tokens=1_250,
    )
    conversation.accept_first_answer("one")
    assert not conversation.is_full
    assert conversation.estimated_tokens == 2
    assert conversation.tokens_left == 1_248

    conversation.followup_messages("second")
    conversation.accept_followup_answer("two")
    assert conversation.is_full


def test_budget_is_low_on_the_last_followup_or_low_tokens():
    on_last_turn = Conversation.start(
        "m", "first", b"image", max_followups=2, max_tokens=10_000
    )
    on_last_turn.accept_first_answer("one")
    assert not on_last_turn.budget_low
    on_last_turn.followup_messages("second")
    on_last_turn.accept_followup_answer("two")
    assert on_last_turn.followups_left == 1
    assert on_last_turn.budget_low

    few_tokens = Conversation.start(
        "m", "x" * 1_040, b"image", max_tokens=300
    )
    few_tokens.accept_first_answer("")
    assert few_tokens.tokens_left == 40
    assert few_tokens.budget_low


def test_large_text_ends_the_context_before_the_turn_limit():
    conversation = Conversation.start("m", "x" * 4_000, b"image", max_tokens=1_000)
    conversation.accept_first_answer("")

    assert conversation.followup_count == 0
    assert conversation.is_full


def test_repr_does_not_embed_the_image():
    conversation = Conversation.start("m", "prompt", b"secret-image-bytes")
    assert "secret-image-bytes" not in repr(conversation)
