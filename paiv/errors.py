"""Turn exceptions into short, actionable messages for the overlay.

Ollama's raw error bodies are never shown: they can be long, and the user only
needs to know whether the server is down, the model is missing or the request
failed. Details go to the log as an exception type.
"""

from __future__ import annotations

from .capture import CaptureError
from .imaging import ImagingError
from .ollama_client import (
    OllamaAPIError,
    OllamaConnectionError,
    OllamaError,
    OllamaHTTPError,
    OllamaProtocolError,
    OllamaTimeoutError,
)
from .platform import PlatformError


def describe_exception(exc: BaseException, *, model: str) -> str:
    if isinstance(exc, OllamaConnectionError):
        return (
            "Ollama isn't running. Start it (open the Ollama app, or run "
            "`ollama serve` in a terminal) and try again."
        )
    if isinstance(exc, OllamaTimeoutError):
        return (
            "Ollama took too long to answer. The first request loads the model "
            "into memory, so it can take a minute on a CPU-only machine."
        )
    if isinstance(exc, OllamaHTTPError):
        if exc.status == 404:
            return (
                f"The model “{model}” isn't installed. Run `paiv setup` (or "
                f"`ollama pull {model}`) and try again."
            )
        if exc.status in {401, 403}:
            return "Ollama refused the request. Check that it is running locally on 127.0.0.1."
        if exc.status >= 500:
            return (
                "Ollama reported a server error. Check its terminal output, then "
                "try again."
            )
        return f"Ollama returned HTTP {exc.status}. Try again, or check `paiv doctor`."
    if isinstance(exc, OllamaAPIError):
        message = str(exc).lower()
        if "not found" in message or "model" in message:
            return (
                f"The model “{model}” isn't installed. Run `paiv setup` (or "
                f"`ollama pull {model}`) and try again."
            )
        return "Ollama could not answer this request. Try a shorter instruction."
    if isinstance(exc, OllamaProtocolError):
        return (
            "Ollama sent an unexpected response. Check that the installed Ollama "
            "version is up to date, then try again."
        )
    if isinstance(exc, (CaptureError, ImagingError, PlatformError)):
        return str(exc)
    if isinstance(exc, OllamaError):
        return "Ollama could not complete the request. Try again, or check `paiv doctor`."
    return (
        f"Something went wrong ({type(exc).__name__}). "
        "See the log with `paiv doctor`."
    )
