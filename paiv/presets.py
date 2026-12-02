"""Curated instructions for the most common screen tasks.

These are deliberately short and general: the user can edit the text in the
prompt field before sending. Keeping the list in code avoids a config surface
that a beginner has to learn, and presets contain no personal data.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Preset:
    label: str
    prompt: str


PRESETS: tuple[Preset, ...] = (
    Preset(
        "Explain",
        "Explain what is shown on this screen. Point out anything that looks wrong "
        "and what I should do next.",
    ),
    Preset(
        "Summarise",
        "Summarise the main content on this screen in a few short bullet points.",
    ),
    Preset(
        "Solve",
        "Solve the task or question shown on this screen. Give the answer first, "
        "then a brief reason.",
    ),
    Preset(
        "Translate",
        "Translate the main text on this screen into English, keeping the meaning "
        "of technical terms.",
    ),
)
