"""Ollama client tests.

Protocol behaviour is tested against an in-process HTTP server, so no model
and no network are needed. Two live tests talk to the real Ollama on
127.0.0.1 and skip themselves when it is not running; the chat smoke test is
opt-in via PAIV_LIVE=1 because it loads a model.
"""

from __future__ import annotations

import base64
import json
import os
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from paiv import logging_setup
from paiv.ollama_client import (
    OllamaAPIError,
    OllamaClient,
    OllamaConnectionError,
    OllamaHTTPError,
    OllamaProtocolError,
)

LIVE_URL = "http://127.0.0.1:11434"
PNG_BYTES = b"\x89PNG\r\n\x1a\nfake-image-bytes"


class FakeOllama:
    def __init__(self) -> None:
        self.requests: list[dict] = []
        self.routes: dict[str, callable] = {}
        outer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def log_message(self, *args):  # silence test output
                pass

            def do_GET(self):
                outer._handle(self)

            def do_POST(self):
                outer._handle(self)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    @property
    def url(self) -> str:
        host, port = self.httpd.server_address[:2]
        return f"http://{host}:{port}"

    def _handle(self, handler: BaseHTTPRequestHandler) -> None:
        length = int(handler.headers.get("Content-Length") or 0)
        body = handler.rfile.read(length) if length else b""
        self.requests.append(
            {
                "method": handler.command,
                "path": handler.path,
                "body": body,
                "headers": dict(handler.headers),
            }
        )
        route = self.routes.get(handler.path)
        if route is None:
            send_json(handler, 404, {"error": "unknown route"})
            return
        route(handler)

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)


def send_json(handler: BaseHTTPRequestHandler, status: int, payload: object) -> None:
    data = json.dumps(payload).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(data)))
    handler.end_headers()
    handler.wfile.write(data)


def send_ndjson(handler: BaseHTTPRequestHandler, events: list[dict], delay: float = 0.0) -> None:
    handler.send_response(200)
    handler.send_header("Content-Type", "application/x-ndjson")
    handler.end_headers()
    for event in events:
        handler.wfile.write((json.dumps(event) + "\n").encode("utf-8"))
        handler.wfile.flush()
        if delay:
            time.sleep(delay)


def send_raw(handler: BaseHTTPRequestHandler, text: str) -> None:
    handler.send_response(200)
    handler.send_header("Content-Type", "application/x-ndjson")
    handler.end_headers()
    handler.wfile.write(text.encode("utf-8"))


@pytest.fixture
def fake():
    server = FakeOllama()
    try:
        yield server
    finally:
        server.close()


@pytest.fixture
def client(fake):
    return OllamaClient(fake.url, timeout=10)


def test_version(fake, client):
    fake.routes["/api/version"] = lambda handler: send_json(handler, 200, {"version": "0.34.2"})
    assert client.version() == "0.34.2"


def test_not_available_when_server_down():
    port = _unused_port()
    assert OllamaClient(f"http://127.0.0.1:{port}", timeout=2).is_available() is False


def test_list_models_parses_details(fake, client):
    fake.routes["/api/tags"] = lambda handler: send_json(
        handler,
        200,
        {
            "models": [
                {
                    "name": "qwen3-vl:2b-instruct",
                    "size": 1930568531,
                    "digest": "abc123",
                    "modified_at": "2026-12-02T17:47:26Z",
                    "details": {
                        "family": "qwen3vl",
                        "parameter_size": "1.7B",
                        "quantization_level": "Q4_K_M",
                    },
                },
                {"name": "b-model:latest", "size": 10},
            ]
        },
    )
    models = client.list_models()
    assert [model.name for model in models] == ["b-model:latest", "qwen3-vl:2b-instruct"]
    first = models[1]
    assert first.size_gb == pytest.approx(1.8, abs=0.05)
    assert first.family == "qwen3vl"
    assert first.parameter_size == "1.7B"
    assert first.quantization == "Q4_K_M"


def test_list_models_rejects_bad_shape(fake, client):
    fake.routes["/api/tags"] = lambda handler: send_json(handler, 200, {"models": "nope"})
    with pytest.raises(OllamaProtocolError):
        client.list_models()


def test_has_model_normalises_tag(fake, client):
    fake.routes["/api/tags"] = lambda handler: send_json(
        handler, 200, {"models": [{"name": "llama3"}]}
    )
    assert client.has_model("llama3") is True
    assert client.has_model("llama3:latest") is True
    assert client.has_model("llama3:8b") is False


def test_chat_streams_tokens_and_stats(fake, client):
    fake.routes["/api/chat"] = lambda handler: send_ndjson(
        handler,
        [
            {"model": "qwen3-vl:2b-instruct", "message": {"role": "assistant", "content": "Hel"}, "done": False},
            {"model": "qwen3-vl:2b-instruct", "message": {"role": "assistant", "content": "lo"}, "done": False},
            {
                "model": "qwen3-vl:2b-instruct",
                "message": {"role": "assistant", "content": ""},
                "done": True,
                "done_reason": "stop",
                "total_duration": 2_000_000_000,
                "load_duration": 100_000_000,
                "prompt_eval_count": 10,
                "prompt_eval_duration": 500_000_000,
                "eval_count": 4,
                "eval_duration": 1_000_000_000,
            },
        ],
        delay=0.01,
    )
    chunks = list(client.chat_stream("qwen3-vl:2b-instruct", "hi"))

    assert "".join(chunk.text for chunk in chunks) == "Hello"
    assert chunks[-1].done is True
    stats = chunks[-1].stats
    assert stats is not None
    assert stats.eval_count == 4
    assert stats.total_seconds == 2.0
    assert stats.tokens_per_second == 4.0


def test_chat_returns_full_result(fake, client):
    fake.routes["/api/chat"] = lambda handler: send_ndjson(
        handler,
        [
            {"message": {"content": "answer"}, "done": False},
            {"message": {"content": ""}, "done": True, "eval_count": 1, "eval_duration": 1_000_000_000},
        ],
    )
    result = client.chat("m", "question")
    assert result.text == "answer"
    assert result.stats.eval_count == 1


def test_chat_sends_single_message_with_base64_image(fake, client):
    fake.routes["/api/chat"] = lambda handler: send_ndjson(
        handler, [{"message": {"content": ""}, "done": True}]
    )
    client.chat("m", "What is shown?", images=[PNG_BYTES], options={"temperature": 0})

    body = json.loads(fake.requests[0]["body"])
    assert fake.requests[0]["path"] == "/api/chat"
    assert body["model"] == "m"
    assert body["stream"] is True
    assert len(body["messages"]) == 1, "each request must start with a fresh conversation"
    assert body["messages"][0]["role"] == "user"
    assert body["messages"][0]["content"] == "What is shown?"
    assert body["messages"][0]["images"] == [base64.b64encode(PNG_BYTES).decode("ascii")]
    assert body["options"] == {"temperature": 0}


def test_chat_stream_messages_sends_history_and_reuses_the_image(fake, client):
    fake.routes["/api/chat"] = lambda handler: send_ndjson(
        handler, [{"message": {"content": ""}, "done": True}]
    )
    messages = [
        {"role": "user", "content": "What is shown?", "images": [PNG_BYTES]},
        {"role": "assistant", "content": "A screenshot."},
        {"role": "user", "content": "What colour is it?"},
    ]
    list(client.chat_stream_messages("m", messages))

    body = json.loads(fake.requests[0]["body"])
    assert [message["role"] for message in body["messages"]] == [
        "user",
        "assistant",
        "user",
    ]
    assert body["messages"][0]["images"] == [base64.b64encode(PNG_BYTES).decode("ascii")]
    assert "images" not in body["messages"][1]
    assert "images" not in body["messages"][2]
    assert body["messages"][2]["content"] == "What colour is it?"


def test_chat_stream_messages_validates_the_conversation(client):
    with pytest.raises(ValueError):
        list(client.chat_stream_messages("m", []))
    with pytest.raises(ValueError):
        list(client.chat_stream_messages("m", [{"role": "tool", "content": "x"}]))
    with pytest.raises(ValueError):
        list(client.chat_stream_messages("m", [{"role": "user", "content": "  "}]))
    with pytest.raises(TypeError):
        list(
            client.chat_stream_messages(
                "m", [{"role": "user", "content": "x", "images": PNG_BYTES}]
            )
        )


def test_http_error_exposes_status_and_message(fake, client):
    fake.routes["/api/tags"] = lambda handler: send_json(handler, 500, {"error": "model load failed"})
    with pytest.raises(OllamaHTTPError) as info:
        client.list_models()
    assert info.value.status == 500
    assert "model load failed" in str(info.value)


def test_inline_api_error(fake, client):
    fake.routes["/api/chat"] = lambda handler: send_ndjson(
        handler, [{"error": "model 'nope' not found"}]
    )
    with pytest.raises(OllamaAPIError, match="not found"):
        list(client.chat_stream("nope", "hi"))


def test_malformed_stream_line(fake, client):
    fake.routes["/api/chat"] = lambda handler: send_raw(handler, "this is not json\n")
    with pytest.raises(OllamaProtocolError):
        list(client.chat_stream("m", "hi"))


def test_stream_without_done_is_protocol_error(fake, client):
    fake.routes["/api/chat"] = lambda handler: send_ndjson(
        handler, [{"message": {"content": "partial"}, "done": False}]
    )
    with pytest.raises(OllamaProtocolError, match="before reporting completion"):
        list(client.chat_stream("m", "hi"))


def test_pull_reports_progress(fake, client):
    fake.routes["/api/pull"] = lambda handler: send_ndjson(
        handler,
        [
            {"status": "pulling manifest"},
            {"status": "pulling digest", "completed": 500, "total": 1000, "digest": "sha256:abc"},
            {"status": "success"},
        ],
    )
    progress = list(client.pull_model("qwen3-vl:2b-instruct"))
    assert progress[0].percent is None
    assert progress[1].percent == 50.0
    assert progress[1].digest == "sha256:abc"
    assert progress[-1].done is True
    assert json.loads(fake.requests[0]["body"]) == {
        "model": "qwen3-vl:2b-instruct",
        "stream": True,
    }


def test_connection_refused_is_typed():
    port = _unused_port()
    with pytest.raises(OllamaConnectionError):
        OllamaClient(f"http://127.0.0.1:{port}", timeout=2).version()


@pytest.mark.parametrize(
    "url",
    [
        "http://192.168.1.10:11434",
        "https://ollama.example.com",
        "ftp://127.0.0.1:11434",
        "http://127.0.0.1:11434/api",
    ],
)
def test_non_loopback_base_url_rejected(url):
    with pytest.raises(ValueError):
        OllamaClient(url)


def test_invalid_inputs_are_rejected_eagerly(client):
    with pytest.raises(ValueError):
        client.chat_stream("m", "   ")
    with pytest.raises(ValueError):
        client.chat_stream("", "hi")
    with pytest.raises(ValueError):
        OllamaClient(client.base_url, timeout=0)
    with pytest.raises(TypeError):
        client.chat_stream("m", "hi", images=["not bytes"])


def test_chat_never_logs_prompt_or_image(fake, tmp_path):
    fake.routes["/api/chat"] = lambda handler: send_ndjson(
        handler,
        [
            {"message": {"content": "SECRET ANSWER"}, "done": False},
            {"message": {"content": ""}, "done": True},
        ],
    )
    log_path = logging_setup.setup_logging(tmp_path / "paiv.log")
    OllamaClient(fake.url, timeout=10).chat("qwen3-vl:2b-instruct", "SECRET PROMPT", images=[PNG_BYTES])
    for handler in logging_setup.get_logger().handlers:
        handler.flush()
    text = log_path.read_text(encoding="utf-8")

    assert "SECRET PROMPT" not in text
    assert "SECRET ANSWER" not in text
    assert "fake-image-bytes" not in text
    assert "event='ollama.chat.start'" in text
    assert "event='ollama.chat.done'" in text
    assert "model='qwen3-vl:2b-instruct'" in text


def _unused_port() -> int:
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]
    finally:
        probe.close()


def _live_client(timeout: float = 5.0) -> OllamaClient:
    client = OllamaClient(LIVE_URL, timeout=timeout)
    try:
        client.version()
    except Exception:
        pytest.skip("Ollama is not running on 127.0.0.1:11434")
    return client


def test_live_list_models():
    models = _live_client().list_models()
    assert models, "Ollama is running but reports no installed models"
    for model in models:
        assert model.name
        assert model.size_bytes >= 0


@pytest.mark.skipif(os.environ.get("PAIV_LIVE") != "1", reason="set PAIV_LIVE=1 to load a model")
def test_live_chat_smoke():
    client = _live_client(timeout=240)
    vision_models = [model.name for model in client.list_models() if "vl" in model.name]
    if not vision_models:
        pytest.skip("no vision model installed")
    result = client.chat(
        vision_models[0],
        "Reply with the single word: ok",
        options={"temperature": 0},
    )
    assert result.text.strip()
    assert result.stats is not None
    assert result.stats.eval_count > 0
