"""One request, on a worker thread.

First turn: capture (monitor or selected region) → resize/encode → stream.
Follow-up turn: reuse the image already held by the in-memory conversation and
just stream the new messages, which avoids a second screenshot and a second
vision pass.

Every object holding the screenshot lives in ``run()`` and is dropped when it
returns; only text chunks cross the thread boundary. Cancelling stops the
emission of further text, but Ollama's HTTP response is not aborted
mid-generation (urllib has no portable way to do that), so the CPU work may
finish quietly in the background.
"""

from __future__ import annotations

import threading
import time

from PySide6.QtCore import QThread, Signal

from .. import logging_setup
from ..capture import capture_screen
from ..errors import describe_exception
from ..imaging import prepare_image
from ..ollama_client import OllamaClient


class RequestWorker(QThread):
    captured = Signal(object)  # bytes of the prepared first-turn screenshot
    chunk = Signal(str)
    finished_ok = Signal(object, str)  # ChatStats | None, full answer text
    failed = Signal(str)

    def __init__(
        self,
        client: OllamaClient,
        model: str,
        prompt: str = "",
        *,
        messages: list[dict] | None = None,
        setting: str = "cursor",
        cursor: tuple[int, int] | None = None,
        region: tuple[int, int, int, int] | None = None,
        max_long_side: int = 1600,
        image_format: str = "png",
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._client = client
        self._model = model
        self._prompt = prompt
        self._messages = messages
        self._setting = setting
        self._cursor = cursor
        self._region = region
        self._max_long_side = max_long_side
        self._image_format = image_format
        self._cancelled = threading.Event()

    def cancel(self) -> None:
        self._cancelled.set()

    @property
    def is_followup(self) -> bool:
        return self._messages is not None

    def run(self) -> None:
        started = time.monotonic()
        logging_setup.log_event("request.start", model=self._model)
        stream = None
        prepared = None
        try:
            if self._messages is None:
                raw = capture_screen(
                    setting=self._setting,
                    cursor=self._cursor,
                    region=self._region,
                )
                if self._cancelled.is_set():
                    return
                prepared = prepare_image(
                    raw,
                    max_long_side=self._max_long_side,
                    image_format=self._image_format,
                )
                raw = None  # drop the full-resolution buffer immediately
                if self._cancelled.is_set():
                    return
                logging_setup.log_event(
                    "request.capture",
                    bytes=len(prepared.data),
                    images=1,
                )
                self.captured.emit(prepared.data)
                messages = [
                    {
                        "role": "user",
                        "content": self._prompt,
                        "images": [prepared.data],
                    }
                ]
            else:
                messages = self._messages

            stream = self._client.chat_stream_messages(self._model, messages)
            parts: list[str] = []
            for piece in stream:
                if self._cancelled.is_set():
                    return
                if piece.text:
                    parts.append(piece.text)
                    self.chunk.emit(piece.text)
                if piece.done:
                    answer = "".join(parts)
                    logging_setup.log_event(
                        "request.done",
                        model=self._model,
                        duration_ms=round((time.monotonic() - started) * 1000),
                    )
                    self.finished_ok.emit(piece.stats, answer)
                    return
            self.finished_ok.emit(None, "".join(parts))
        except Exception as exc:
            if self._cancelled.is_set():
                return
            logging_setup.log_error("request.error", exc, model=self._model)
            self.failed.emit(describe_exception(exc, model=self._model))
        finally:
            if stream is not None:
                close = getattr(stream, "close", None)
                if close is not None:
                    try:
                        close()
                    except Exception:
                        pass
            prepared = None
            # Drop the instruction/history as soon as they are no longer needed.
            self._prompt = ""
            self._messages = None
