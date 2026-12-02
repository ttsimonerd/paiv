from __future__ import annotations

from dataclasses import dataclass

import pytest

from paiv.ollama_client import ModelInfo, OllamaConnectionError
from paiv.wizard import install_ollama


class FakeClient:
    def __init__(self, *, version="0.34.2", error=None, models=(), tag_error=None):
        self.version_value = version
        self.error = error
        self.models = tuple(models)
        self.tag_error = tag_error

    def version(self):
        if self.error is not None:
            raise self.error
        return self.version_value

    def list_models(self):
        if self.tag_error is not None:
            raise self.tag_error
        return [ModelInfo(name=name) for name in self.models]


def test_status_when_running():
    status = install_ollama.status(
        FakeClient(models=("qwen3-vl:4b-instruct",)), which=lambda name: "/usr/bin/ollama"
    )
    assert status.running is True
    assert status.version == "0.34.2"
    assert status.binary == "/usr/bin/ollama"
    assert status.models == ("qwen3-vl:4b-instruct",)
    assert status.error == ""


def test_status_reports_not_running_and_binary_presence():
    status = install_ollama.status(
        FakeClient(error=OllamaConnectionError("refused")), which=lambda name: None
    )
    assert status.running is False
    assert status.binary is None
    assert status.error == "OllamaConnectionError"


def test_status_survives_model_list_failure():
    status = install_ollama.status(
        FakeClient(tag_error=OllamaConnectionError("boom")), which=lambda name: "/usr/bin/ollama"
    )
    assert status.running is True
    assert status.models == ()


def test_wait_until_running_polls_until_available():
    class Flaky(FakeClient):
        def __init__(self):
            super().__init__()
            self.calls = 0

        def version(self):
            self.calls += 1
            if self.calls < 3:
                raise OllamaConnectionError("not yet")
            return "0.34.2"

    delays = []
    status = install_ollama.wait_until_running(
        Flaky(), attempts=5, delay=1.5, sleep=delays.append
    )
    assert status.running is True
    assert delays == [1.5, 1.5]


def test_wait_until_running_gives_up():
    delays = []
    status = install_ollama.wait_until_running(
        FakeClient(error=OllamaConnectionError("down")),
        attempts=2,
        delay=0.5,
        sleep=delays.append,
    )
    assert status.running is False
    assert delays == [0.5, 0.5]


@dataclass
class Env:
    os_name: str


@pytest.mark.parametrize(
    ("os_name", "needle"),
    [
        ("linux", "curl -fsSL https://ollama.com/install.sh | sh"),
        ("windows", "https://ollama.com/download/windows"),
        ("macos", "https://ollama.com/download/mac"),
    ],
)
def test_install_guidance_is_specific(os_name, needle):
    text = "\n".join(install_ollama.install_guidance(Env(os_name)))
    assert needle in text


@pytest.mark.parametrize(
    ("os_name", "needle"),
    [
        ("linux", "systemctl start ollama"),
        ("windows", "Start menu"),
        ("macos", "Open the Ollama app"),
    ],
)
def test_start_guidance_is_specific(os_name, needle):
    text = "\n".join(install_ollama.start_guidance(Env(os_name)))
    assert needle in text
