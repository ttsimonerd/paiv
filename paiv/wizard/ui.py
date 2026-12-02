"""Beginner-friendly terminal output: prompts, colours, progress.

Plain stdlib only, because the wizard runs before the virtual environment
exists. Colour is used when the output is a terminal and ``NO_COLOR`` is unset;
redirected output and test captures stay free of escape codes. Progress lines
fall back to a single final line when there is no terminal.
"""

from __future__ import annotations

import os
import sys
import time
from dataclasses import dataclass, field
from typing import Callable, Iterable, TextIO

RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
RED = "\033[31m"
CYAN = "\033[36m"

DEFAULT_PROBE_SECONDS = 20.0


class PrompterError(RuntimeError):
    """A question has no answer in unattended mode."""


def supports_color(stream: TextIO) -> bool:
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("FORCE_COLOR"):
        return True
    isatty = getattr(stream, "isatty", None)
    try:
        return bool(isatty and isatty())
    except (OSError, ValueError):
        return False


@dataclass(frozen=True)
class Choice:
    value: str
    label: str
    detail: str = ""


class Prompter:
    """Thin wrapper over ``input``/``print`` that can also run unattended."""

    def __init__(
        self,
        *,
        input_fn: Callable[[str], str] | None = None,
        writer: TextIO | None = None,
        color: bool | None = None,
        interactive: bool | None = None,
    ) -> None:
        self.writer = writer if writer is not None else sys.stdout
        self.input_fn = input_fn if input_fn is not None else input
        if interactive is None:
            isatty = getattr(sys.stdin, "isatty", None)
            interactive = bool(isatty and isatty())
        self.interactive = interactive
        self.color = supports_color(self.writer) if color is None else color
        self.live = self.color and getattr(self.writer, "isatty", lambda: False)()

    # -- writing --------------------------------------------------------

    def write(self, text: str = "", *, newline: bool = True) -> None:
        output = text + ("\n" if newline else "")
        try:
            self.writer.write(output)
        except UnicodeEncodeError:
            # Older Windows code pages cannot represent every typographic
            # character. Show a replacement instead of aborting setup.
            encoding = getattr(self.writer, "encoding", None) or "ascii"
            self.writer.write(output.encode(encoding, "replace").decode(encoding, "replace"))
        self.writer.flush()

    def _styled(self, text: str, code: str) -> str:
        return f"{code}{text}{RESET}" if self.color else text

    def title(self, text: str) -> None:
        self.write()
        self.write(self._styled(text, BOLD))
        self.write(self._styled("-" * min(len(text), 72), DIM))

    def step(self, number: int, total: int, text: str) -> None:
        self.write()
        self.write(self._styled(f"[{number}/{total}] {text}", BOLD + CYAN))

    def plain(self, text: str = "") -> None:
        self.write(text)

    def info(self, text: str) -> None:
        self.write(f"  {text}")

    def dim(self, text: str) -> None:
        self.write(self._styled(text, DIM))

    def ok(self, text: str) -> None:
        self.write(f"  {self._styled('ok', GREEN)}  {text}")

    def warn(self, text: str) -> None:
        self.write(f"  {self._styled('!', YELLOW)}   {text}")

    def fail(self, text: str) -> None:
        self.write(f"  {self._styled('x', RED)}   {text}")

    def bullet(self, text: str) -> None:
        self.write(f"  - {text}")

    def pause(self, message: str = "Press Enter to close this window.") -> None:
        """Hold a console opened by the installer so errors stay readable."""
        if sys.stdin is None:
            return
        try:
            self.input_fn(f"  {message} ")
        except (EOFError, OSError, KeyboardInterrupt):
            pass

    def write_live(self, text: str, *, final: bool = False) -> None:
        """Rewrite one line in place, or print it once when not a terminal."""
        if self.live:
            if final:
                self.writer.write(f"\r{text}\033[K\n")
            else:
                self.writer.write(f"\r{text}\033[K")
            self.writer.flush()
        elif final:
            self.write(text)

    # -- asking ---------------------------------------------------------

    def ask(
        self,
        question: str,
        *,
        default: str | None = None,
        validate: Callable[[str], str | None] | None = None,
        attempts: int = 3,
    ) -> str:
        if not self.interactive:
            if default is None:
                raise PrompterError(f"unattended setup has no answer for: {question}")
            return default

        suffix = f" [{default}]" if default else ""
        for _ in range(attempts):
            try:
                raw = self.input_fn(f"  {question}{suffix}: ")
            except EOFError:
                raw = ""
            answer = raw.strip()
            if not answer:
                if default is None:
                    self.warn("Please type an answer.")
                    continue
                return default
            if validate is not None:
                problem = validate(answer)
                if problem:
                    self.warn(problem)
                    continue
            return answer
        if default is not None:
            self.warn(f"Keeping {default}.")
            return default
        raise PrompterError(f"no valid answer for: {question}")

    def ask_yes_no(self, question: str, *, default: bool = True) -> bool:
        if not self.interactive:
            return default
        hint = "Y/n" if default else "y/N"
        for _ in range(3):
            try:
                raw = self.input_fn(f"  {question} [{hint}]: ")
            except EOFError:
                raw = ""
            answer = raw.strip().lower()
            if not answer:
                return default
            if answer in {"y", "yes"}:
                return True
            if answer in {"n", "no"}:
                return False
            self.warn("Please answer y or n.")
        return default

    def choose(self, question: str, choices: Iterable[Choice], *, default: int = 0) -> Choice:
        options = list(choices)
        if not options:
            raise PrompterError(f"no choices for: {question}")
        default = max(0, min(default, len(options) - 1))

        for index, option in enumerate(options, start=1):
            marker = self._styled(" (recommended)", GREEN)
            line = f"  {index}. {option.label}{marker if index - 1 == default else ''}"
            if option.detail:
                line += f"\n     {self._styled(option.detail, DIM)}"
            self.write(line)

        if not self.interactive:
            return options[default]

        for _ in range(3):
            try:
                raw = self.input_fn(f"  {question} [1-{len(options)}, Enter for {default + 1}]: ")
            except EOFError:
                raw = ""
            answer = raw.strip()
            if not answer:
                return options[default]
            if answer.isdigit() and 1 <= int(answer) <= len(options):
                return options[int(answer) - 1]
            lowered = answer.lower()
            for option in options:
                if lowered in {option.value.lower(), option.label.lower()}:
                    return option
            self.warn(f"Choose a number between 1 and {len(options)}.")
        return options[default]


# -- progress display ---------------------------------------------------


def format_size(num_bytes: float | int | None) -> str:
    if num_bytes is None:
        return "?"
    value = float(num_bytes)
    if value < 1024:
        return f"{int(value)} B"
    for unit in ("KB", "MB", "GB", "TB"):
        value /= 1024.0
        if value < 1024 or unit == "TB":
            return f"{value:.0f} {unit}" if unit == "KB" else f"{value:.1f} {unit}"
    return f"{value:.1f} TB"


def format_duration(seconds: float) -> str:
    seconds = max(0, int(round(seconds)))
    if seconds < 60:
        return f"{seconds}s"
    minutes, rest = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes}m {rest:02d}s"
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes:02d}m"


def render_bar(fraction: float | None, width: int = 24) -> str:
    width = max(4, width)
    if fraction is None:
        return "[" + " " * width + "]"
    clamped = min(1.0, max(0.0, float(fraction)))
    filled = int(round(clamped * width))
    return "[" + "#" * filled + "-" * (width - filled) + "]"


class ProgressLine:
    """One self-updating line; prints only the final state without a terminal."""

    def __init__(
        self,
        prompter: Prompter,
        label: str,
        *,
        width: int = 24,
        min_interval: float = 0.15,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.prompter = prompter
        self.label = label
        self.width = width
        self.min_interval = min_interval
        self.clock = clock
        self.started = clock()
        self._last = 0.0

    def update(self, fraction: float | None, detail: str = "") -> None:
        now = self.clock()
        if now - self._last < self.min_interval:
            return
        self._last = now
        if fraction is None:
            text = f"  {self.label} {detail}".rstrip()
        else:
            text = f"  {self.label} {render_bar(fraction, self.width)} {fraction * 100:3.0f}% {detail}"
        self.prompter.write_live(text.rstrip())

    def finish(self, detail: str = "") -> None:
        elapsed = format_duration(self.clock() - self.started)
        text = f"  {self.label} done in {elapsed}" + (f"; {detail}" if detail else "")
        self.prompter.write_live(text, final=True)


@dataclass
class PullTracker:
    """Aggregate Ollama's per-layer pull events into one overall fraction.

    Ollama reports progress for each blob separately, so the same model can
    appear to jump forwards and backwards. Keeping the latest numbers per
    digest and summing them gives a monotonic, truthful total.
    """

    layers: dict[str, tuple[int, int]] = field(default_factory=dict)
    status: str = ""

    def update(self, progress) -> float | None:
        if progress.status:
            self.status = progress.status
        if progress.completed is not None and progress.total:
            digest = getattr(progress, "digest", "") or "manifest"
            self.layers[digest] = (progress.completed, progress.total)
        total = sum(size for _, size in self.layers.values())
        if total <= 0:
            return None
        done = sum(min(completed, size) for completed, size in self.layers.values())
        return done / total

    def detail(self) -> str:
        if not self.layers:
            return self.status
        done = sum(min(completed, size) for completed, size in self.layers.values())
        total = sum(size for _, size in self.layers.values())
        return f"{format_size(done)} / {format_size(total)}"
