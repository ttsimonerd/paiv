"""Minimal Ollama client over stdlib ``urllib``.

Only the four endpoints paiv needs: ``/api/version`` (health), ``/api/tags``
(installed models), ``/api/chat`` (streaming vision request) and
``/api/pull`` (wizard model download). The client refuses any non-loopback
URL, so screen content can only ever reach this machine.

Every chat request carries exactly one fresh user message, so there is no
conversation history to leak between screenshots.
"""

from __future__ import annotations

import base64
import http.client
import json
import socket
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Iterable, Iterator

from . import logging_setup
from .config import DEFAULT_OLLAMA_URL, normalize_ollama_url

MAX_ERROR_CHARS = 300
MAX_JSON_BYTES = 8 * 1024 * 1024


class OllamaError(RuntimeError):
    """Base class for every failure raised by this client."""


class OllamaConnectionError(OllamaError):
    """Ollama is not running or not reachable."""


class OllamaTimeoutError(OllamaError):
    """Ollama accepted the connection but did not answer in time."""


class OllamaHTTPError(OllamaError):
    """Ollama answered with a non-2xx HTTP status."""

    def __init__(self, status: int, message: str = "") -> None:
        self.status = status
        self.message = message
        detail = f": {message}" if message else ""
        super().__init__(f"Ollama returned HTTP {status}{detail}")


class OllamaAPIError(OllamaError):
    """Ollama reported an error inside a streaming response."""


class OllamaProtocolError(OllamaError):
    """Ollama sent something other than the documented NDJSON stream."""


@dataclass(frozen=True)
class ModelInfo:
    name: str
    size_bytes: int = 0
    digest: str = ""
    modified_at: str = ""
    family: str = ""
    parameter_size: str = ""
    quantization: str = ""

    @property
    def size_gb(self) -> float:
        return round(self.size_bytes / (1024**3), 2)


@dataclass(frozen=True)
class ChatStats:
    model: str = ""
    total_duration_ns: int = 0
    load_duration_ns: int = 0
    prompt_eval_count: int = 0
    prompt_eval_duration_ns: int = 0
    eval_count: int = 0
    eval_duration_ns: int = 0

    @property
    def total_seconds(self) -> float:
        return self.total_duration_ns / 1e9

    @property
    def load_seconds(self) -> float:
        return self.load_duration_ns / 1e9

    @property
    def tokens_per_second(self) -> float:
        if self.eval_duration_ns <= 0:
            return 0.0
        return self.eval_count / (self.eval_duration_ns / 1e9)


@dataclass(frozen=True)
class ChatChunk:
    text: str = ""
    done: bool = False
    stats: ChatStats | None = None


@dataclass(frozen=True)
class ChatResult:
    text: str
    stats: ChatStats | None = None


@dataclass(frozen=True)
class PullProgress:
    status: str = ""
    completed: int | None = None
    total: int | None = None
    percent: float | None = None
    done: bool = False
    digest: str = ""


class OllamaClient:
    """Blocking, streaming client. One request per method call."""

    def __init__(self, base_url: str = DEFAULT_OLLAMA_URL, timeout: float = 300.0) -> None:
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout <= 0:
            raise ValueError("timeout must be a positive number of seconds")
        normalized = normalize_ollama_url(base_url)
        if normalized is None:
            raise ValueError(
                "base_url must be an http URL on 127.0.0.1 or localhost; "
                "paiv never contacts remote servers"
            )
        self.base_url = normalized
        self.timeout = float(timeout)

    def __repr__(self) -> str:
        return f"OllamaClient(base_url={self.base_url!r}, timeout={self.timeout:g})"

    # -- health ---------------------------------------------------------

    def version(self) -> str:
        with self._open("/api/version") as response:
            payload = self._read_json_object(response, "/api/version")
        version = payload.get("version")
        if not isinstance(version, str) or not version:
            raise OllamaProtocolError("/api/version did not include a version string")
        return version

    def is_available(self) -> bool:
        try:
            self.version()
        except OllamaError:
            return False
        return True

    # -- models ---------------------------------------------------------

    def list_models(self) -> list[ModelInfo]:
        with self._open("/api/tags") as response:
            payload = self._read_json_object(response, "/api/tags")
        entries = payload.get("models")
        if not isinstance(entries, list):
            raise OllamaProtocolError("/api/tags did not return a models list")

        models: list[ModelInfo] = []
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            name = entry.get("name") or entry.get("model")
            if not isinstance(name, str) or not name:
                continue
            details = entry.get("details")
            if not isinstance(details, dict):
                details = {}
            models.append(
                ModelInfo(
                    name=name,
                    size_bytes=_as_int(entry.get("size")),
                    digest=str(entry.get("digest") or ""),
                    modified_at=str(entry.get("modified_at") or ""),
                    family=str(details.get("family") or ""),
                    parameter_size=str(details.get("parameter_size") or ""),
                    quantization=str(details.get("quantization_level") or ""),
                )
            )
        models.sort(key=lambda model: model.name)
        return models

    def has_model(self, name: str) -> bool:
        wanted = _with_default_tag(name)
        return any(_with_default_tag(model.name) == wanted for model in self.list_models())

    # -- chat -----------------------------------------------------------

    def chat_stream(
        self,
        model: str,
        prompt: str,
        images: Iterable[bytes] = (),
        options: dict | None = None,
        keep_alive: str | int | None = None,
    ) -> Iterator[ChatChunk]:
        """Stream a single-turn request as ``ChatChunk`` objects.

        ``images`` are raw encoded image bytes (PNG/JPEG); they are base64
        encoded on the wire and never written anywhere.
        """
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("prompt must be a non-empty string")
        return self.chat_stream_messages(
            model,
            [{"role": "user", "content": prompt, "images": list(images)}],
            options,
            keep_alive,
        )

    def chat_stream_messages(
        self,
        model: str,
        messages: Iterable[dict],
        options: dict | None = None,
        keep_alive: str | int | None = None,
    ) -> Iterator[ChatChunk]:
        """Stream a multi-turn request.

        Only the first user message normally carries an image; follow-up turns
        reuse it from the caller's in-memory conversation. The message list is
        copied and encoded here, so the caller can drop it as soon as the
        request is sent.
        """
        payload = self._messages_payload(model, messages, options, keep_alive)
        return self._stream_chat(payload)

    def chat(
        self,
        model: str,
        prompt: str,
        images: Iterable[bytes] = (),
        options: dict | None = None,
        keep_alive: str | int | None = None,
    ) -> ChatResult:
        parts: list[str] = []
        stats: ChatStats | None = None
        for chunk in self.chat_stream(model, prompt, images, options, keep_alive):
            if chunk.text:
                parts.append(chunk.text)
            if chunk.done:
                stats = chunk.stats
        return ChatResult(text="".join(parts), stats=stats)

    def _messages_payload(
        self,
        model: str,
        messages: Iterable[dict],
        options: dict | None,
        keep_alive: str | int | None,
    ) -> dict:
        if not isinstance(model, str) or not model.strip():
            raise ValueError("model must be a non-empty string")
        if not isinstance(messages, (list, tuple)) or not messages:
            raise ValueError("messages must be a non-empty list")
        if options is not None and not isinstance(options, dict):
            raise TypeError("options must be a dict")

        normalized: list[dict] = []
        for message in messages:
            if not isinstance(message, dict):
                raise TypeError("each message must be a dict")
            role = message.get("role")
            if role not in {"user", "assistant", "system"}:
                raise ValueError(f"invalid message role {role!r}")
            content = message.get("content")
            if not isinstance(content, str) or not content.strip():
                raise ValueError("each message needs non-empty text content")
            images = message.get("images") or ()
            if isinstance(images, (bytes, bytearray, memoryview)):
                raise TypeError("message images must be a sequence of bytes")

            encoded_images: list[str] = []
            for image in images:
                if isinstance(image, memoryview):
                    image = image.tobytes()
                if not isinstance(image, (bytes, bytearray)):
                    raise TypeError("images must be bytes")
                encoded_images.append(base64.b64encode(bytes(image)).decode("ascii"))

            entry: dict = {"role": role, "content": content}
            if encoded_images:
                entry["images"] = encoded_images
            normalized.append(entry)

        payload: dict = {
            "model": model.strip(),
            "messages": normalized,
            "stream": True,
        }
        if options:
            payload["options"] = dict(options)
        if keep_alive is not None:
            payload["keep_alive"] = keep_alive
        return payload

    def _stream_chat(self, payload: dict) -> Iterator[ChatChunk]:
        model = payload["model"]
        started = time.monotonic()
        first_token_at: float | None = None
        image_count = sum(len(message.get("images", ())) for message in payload["messages"])
        logging_setup.log_event("ollama.chat.start", model=model, images=image_count)
        try:
            with self._open("/api/chat", payload) as response:
                for line in _read_lines(response):
                    event = _parse_object(line)
                    error = event.get("error")
                    if error:
                        raise OllamaAPIError(str(error)[:MAX_ERROR_CHARS])

                    message = event.get("message")
                    text = ""
                    if isinstance(message, dict):
                        content = message.get("content")
                        if isinstance(content, str):
                            text = content

                    if text:
                        if first_token_at is None:
                            first_token_at = time.monotonic()
                        yield ChatChunk(text=text)

                    if event.get("done"):
                        stats = _stats(event, model)
                        first_ms = (
                            0 if first_token_at is None else round((first_token_at - started) * 1000)
                        )
                        logging_setup.log_event(
                            "ollama.chat.done",
                            model=model,
                            duration_ms=round((time.monotonic() - started) * 1000),
                            first_token_ms=first_ms,
                            tokens=stats.eval_count,
                            tokens_per_second=round(stats.tokens_per_second, 1),
                        )
                        yield ChatChunk(text="", done=True, stats=stats)
                        return
            raise OllamaProtocolError("Ollama closed the stream before reporting completion")
        except OllamaError as exc:
            logging_setup.log_error("ollama.chat.error", exc, model=model)
            raise

    # -- pull -----------------------------------------------------------

    def pull_model(self, model: str) -> Iterator[PullProgress]:
        if not isinstance(model, str) or not model.strip():
            raise ValueError("model must be a non-empty string")
        payload = {"model": model.strip(), "stream": True}
        return self._stream_pull(payload)

    def _stream_pull(self, payload: dict) -> Iterator[PullProgress]:
        model = payload["model"]
        try:
            with self._open("/api/pull", payload) as response:
                for line in _read_lines(response):
                    event = _parse_object(line)
                    error = event.get("error")
                    if error:
                        raise OllamaAPIError(str(error)[:MAX_ERROR_CHARS])

                    status = event.get("status")
                    status = status if isinstance(status, str) else ""
                    completed = event.get("completed")
                    completed = completed if isinstance(completed, int) else None
                    total = event.get("total")
                    total = total if isinstance(total, int) else None
                    percent = (
                        round(completed / total * 100, 1)
                        if completed is not None and total
                        else None
                    )
                    digest = event.get("digest")
                    digest = digest if isinstance(digest, str) else ""
                    if status == "success":
                        logging_setup.log_event("ollama.pull.done", model=model)
                    yield PullProgress(
                        status=status,
                        completed=completed,
                        total=total,
                        percent=percent,
                        done=status == "success",
                        digest=digest,
                    )
        except OllamaError as exc:
            logging_setup.log_error("ollama.pull.error", exc, model=model)
            raise

    # -- transport ------------------------------------------------------

    def _open(self, path: str, payload: dict | None = None):
        data = None
        headers = {"Accept": "application/json"}
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(
            self.base_url + path,
            data=data,
            headers=headers,
            method="POST" if data is not None else "GET",
        )
        try:
            return urllib.request.urlopen(request, timeout=self.timeout)
        except urllib.error.HTTPError as exc:
            raise _http_error(exc) from None
        except urllib.error.URLError as exc:
            reason = exc.reason
            if isinstance(reason, TimeoutError):
                raise OllamaTimeoutError(
                    f"Ollama at {self.base_url} did not answer within {self.timeout:g}s"
                ) from None
            raise OllamaConnectionError(
                f"cannot reach Ollama at {self.base_url} ({type(reason).__name__})"
            ) from None
        except TimeoutError:
            raise OllamaTimeoutError(
                f"Ollama at {self.base_url} did not answer within {self.timeout:g}s"
            ) from None

    def _read_json_object(self, response, endpoint: str) -> dict:
        try:
            raw = response.read(MAX_JSON_BYTES + 1)
        except TimeoutError:
            raise OllamaTimeoutError(f"timed out reading {endpoint}") from None
        except (http.client.IncompleteRead, ConnectionError) as exc:
            raise OllamaProtocolError(f"{endpoint} response broke ({type(exc).__name__})") from None
        if len(raw) > MAX_JSON_BYTES:
            raise OllamaProtocolError(f"{endpoint} response is unreasonably large")
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise OllamaProtocolError(f"{endpoint} did not return JSON") from None
        if not isinstance(payload, dict):
            raise OllamaProtocolError(f"{endpoint} did not return a JSON object")
        return payload


def _read_lines(response) -> Iterator[str]:
    try:
        while True:
            raw = response.readline()
            if not raw:
                return
            line = raw.decode("utf-8", "replace").strip()
            if line:
                yield line
    except TimeoutError:
        raise OllamaTimeoutError("timed out while reading from Ollama") from None
    except (http.client.IncompleteRead, ConnectionError) as exc:
        raise OllamaProtocolError(f"connection to Ollama broke ({type(exc).__name__})") from None


def _parse_object(line: str) -> dict:
    try:
        event = json.loads(line)
    except json.JSONDecodeError:
        raise OllamaProtocolError("Ollama sent a line that was not JSON") from None
    if not isinstance(event, dict):
        raise OllamaProtocolError("Ollama sent JSON that was not an object")
    return event


def _http_error(exc: urllib.error.HTTPError) -> OllamaHTTPError:
    message = ""
    try:
        body = exc.read(4096).decode("utf-8", "replace")
        try:
            payload = json.loads(body)
        except json.JSONDecodeError:
            payload = None
        if isinstance(payload, dict):
            message = str(payload.get("error") or "")
        else:
            message = body
    except OSError:
        pass
    finally:
        exc.close()
    return OllamaHTTPError(exc.code, message.strip()[:MAX_ERROR_CHARS])


def _stats(event: dict, model: str) -> ChatStats:
    return ChatStats(
        model=str(event.get("model") or model),
        total_duration_ns=_as_int(event.get("total_duration")),
        load_duration_ns=_as_int(event.get("load_duration")),
        prompt_eval_count=_as_int(event.get("prompt_eval_count")),
        prompt_eval_duration_ns=_as_int(event.get("prompt_eval_duration")),
        eval_count=_as_int(event.get("eval_count")),
        eval_duration_ns=_as_int(event.get("eval_duration")),
    )


def _as_int(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    return value


def _with_default_tag(name: str) -> str:
    """``llama3`` and ``llama3:latest`` refer to the same installed model."""
    text = name.strip()
    if ":" not in text.rsplit("/", 1)[-1]:
        return text + ":latest"
    return text
