"""Detect Ollama and explain how to install or start it.

paiv does not run installers or ``sudo`` commands on the user's behalf:
downloading and installing system software is a decision the user makes, and
a silent ``curl | sh`` would be both surprising and unauditable. The wizard
prints the exact official command and then re-checks.
"""

from __future__ import annotations

import shutil
import time
from dataclasses import dataclass
from typing import Callable

from ..ollama_client import OllamaClient, OllamaError


@dataclass(frozen=True)
class OllamaStatus:
    binary: str | None
    running: bool
    version: str = ""
    models: tuple[str, ...] = ()
    error: str = ""


def status(client: OllamaClient, *, which: Callable[[str], str | None] = shutil.which) -> OllamaStatus:
    binary = which("ollama")
    try:
        version = client.version()
    except OllamaError as exc:
        return OllamaStatus(binary=binary, running=False, error=type(exc).__name__)

    try:
        models = tuple(model.name for model in client.list_models())
    except OllamaError:
        models = ()
    return OllamaStatus(binary=binary, running=True, version=version, models=models)


def wait_until_running(
    client: OllamaClient,
    *,
    attempts: int = 10,
    delay: float = 2.0,
    sleep: Callable[[float], None] = time.sleep,
    on_wait: Callable[[int], None] | None = None,
) -> OllamaStatus:
    """Poll until Ollama answers, so a just-started service is not missed."""
    result = status(client)
    attempt = 0
    while not result.running and attempt < attempts:
        attempt += 1
        if on_wait is not None:
            on_wait(attempt)
        sleep(delay)
        result = status(client)
    return result


def install_guidance(env) -> list[str]:
    if env.os_name == "windows":
        return [
            "Download and run the installer: https://ollama.com/download/windows",
            "Then start Ollama from the Start menu; it stays in the notification area.",
        ]
    if env.os_name == "macos":
        return [
            "Download it from https://ollama.com/download/mac",
            "Then open the Ollama app.",
        ]
    return [
        "Install it with:  curl -fsSL https://ollama.com/install.sh | sh",
        "or download it from https://ollama.com/download/linux",
        "Start it with:  sudo systemctl start ollama   (or run `ollama serve` in another terminal)",
    ]


def start_guidance(env) -> list[str]:
    if env.os_name == "windows":
        return [
            "Start Ollama from the Start menu (or run `ollama app.exe`).",
            "The tray icon must stay running while you use paiv.",
        ]
    if env.os_name == "macos":
        return ["Open the Ollama app."]
    return [
        "Start it with:  sudo systemctl start ollama",
        "If that is not available, run `ollama serve` in another terminal and leave it open.",
    ]
