"""A conversation that lives only as long as the overlay is open.

The first turn carries the screenshot bytes. Follow-up turns reuse that image
by keeping the whole message list in memory, so Ollama does not have to see a
new screenshot for every question. Hiding the overlay, clearing it, cancelling
or changing the model drops the object; nothing is ever written to disk.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .config import (
    DEFAULT_MAX_CONTEXT_TOKENS,
    DEFAULT_MAX_FOLLOWUPS,
    TEXT_CHARS_PER_TOKEN,
)

Message = dict[str, object]

#: Defaults keep long conversations fast and their prompt cost bounded.
#: The settings card can override both limits per conversation.
MAX_FOLLOWUPS = DEFAULT_MAX_FOLLOWUPS
MAX_TOKENS = DEFAULT_MAX_CONTEXT_TOKENS
LOW_TOKEN_FRACTION = 0.15


@dataclass
class Conversation:
    model: str
    messages: list[Message] = field(default_factory=list, repr=False)
    pending: Message | None = field(default=None, repr=False)
    max_followups: int = MAX_FOLLOWUPS
    max_tokens: int = MAX_TOKENS

    @classmethod
    def start(
        cls,
        model: str,
        prompt: str,
        image: bytes,
        *,
        max_followups: int = MAX_FOLLOWUPS,
        max_tokens: int = MAX_TOKENS,
    ) -> Conversation:
        return cls(
            model=model,
            messages=[{"role": "user", "content": prompt, "images": [image]}],
            max_followups=max_followups,
            max_tokens=max_tokens,
        )

    def followup_messages(self, prompt: str) -> list[Message]:
        """Messages to send for a follow-up; the answer is recorded later."""
        if self.pending is not None:
            raise RuntimeError("a follow-up is already in flight")
        if self.is_full:
            raise RuntimeError("the conversation context is full")
        self.pending = {"role": "user", "content": prompt}
        return [*self.messages, self.pending]

    def accept_first_answer(self, answer: str) -> None:
        self.messages.append({"role": "assistant", "content": answer})

    def accept_followup_answer(self, answer: str) -> None:
        if self.pending is None:
            raise RuntimeError("no follow-up is in flight")
        self.messages.extend([self.pending, {"role": "assistant", "content": answer}])
        self.pending = None

    def cancel(self) -> None:
        self.pending = None

    @property
    def followup_count(self) -> int:
        """Completed follow-up turns (the first answer is turn zero)."""
        return max(0, (len(self.messages) - 2) // 2)

    @property
    def followups_left(self) -> int:
        return max(0, self.max_followups - self.followup_count)

    @property
    def text_chars(self) -> int:
        """Text carried by the conversation, excluding image bytes."""
        return sum(
            len(str(message.get("content", ""))) for message in self.messages
        )

    @property
    def estimated_tokens(self) -> int:
        return (self.text_chars + TEXT_CHARS_PER_TOKEN - 1) // TEXT_CHARS_PER_TOKEN

    @property
    def tokens_left(self) -> int:
        return max(0, self.max_tokens - self.estimated_tokens)

    @property
    def budget_low(self) -> bool:
        low_tokens = self.tokens_left <= max(
            1, round(self.max_tokens * LOW_TOKEN_FRACTION)
        )
        return low_tokens or self.followups_left <= 1

    @property
    def is_full(self) -> bool:
        return self.followups_left == 0 or self.tokens_left == 0

    @property
    def has_image(self) -> bool:
        return bool(self.messages) and bool(self.messages[0].get("images"))
