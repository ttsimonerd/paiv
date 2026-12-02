"""Make Windows console output safe when stdout is redirected.

Windows Python uses the locale code page (often cp1252) for redirected output.
The wizard and doctor contain a few typographic characters, so writing them
there used to raise ``UnicodeEncodeError`` and close the setup window with no
useful message. Reconfiguring the existing streams with ``errors="replace"``
keeps the console's encoding but guarantees that output can never crash.
"""

from __future__ import annotations

import sys
from typing import TextIO


def configure_console() -> None:
    """Prevent encoding errors on stdout/stderr without changing their encoding."""
    for stream in (getattr(sys, "stdout", None), getattr(sys, "stderr", None)):
        _make_safe(stream)


def _make_safe(stream: TextIO | None) -> None:
    if stream is None:
        return
    reconfigure = getattr(stream, "reconfigure", None)
    if reconfigure is None:
        return
    try:
        reconfigure(errors="replace")
    except (OSError, ValueError):
        # Closed, detached or already reconfigured streams can reject this;
        # there is nothing useful to do, and output should still be attempted.
        pass
