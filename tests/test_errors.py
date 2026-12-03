from __future__ import annotations

from paiv import errors
from paiv.capture import CaptureError
from paiv.ollama_client import (
    OllamaAPIError,
    OllamaConnectionError,
    OllamaHTTPError,
    OllamaProtocolError,
    OllamaTimeoutError,
)

LOCAL = "qwen3-vl:4b-instruct"
CLOUD = "gemma4:31b-cloud"


def test_connection_error_explains_how_to_start_ollama():
    message = errors.describe_exception(OllamaConnectionError("refused"), model=LOCAL)
    assert "ollama serve" in message


def test_timeout_mentions_the_first_load():
    message = errors.describe_exception(OllamaTimeoutError("slow"), model=LOCAL)
    assert "first request" in message


def test_local_missing_model_suggests_pull():
    message = errors.describe_exception(
        OllamaHTTPError(404, "model not found"), model=LOCAL
    )
    assert f"ollama pull {LOCAL}" in message


def test_cloud_missing_model_suggests_signin_not_pull():
    message = errors.describe_exception(
        OllamaHTTPError(404, "model not found"), model=CLOUD
    )
    assert "ollama signin" in message
    assert "ollama pull" not in message


def test_cloud_auth_error_suggests_signin():
    for status in (401, 403):
        message = errors.describe_exception(
            OllamaHTTPError(status, "unauthorized"), model=CLOUD
        )
        assert "ollama signin" in message


def test_cloud_payment_required_suggests_credits():
    body = "Add usage credits or subscribe and save up to 66%: https://ollama.com/plans"
    message = errors.describe_exception(OllamaHTTPError(402, body), model=CLOUD)
    assert "credits" in message
    assert "https://ollama.com/plans" in message


def test_cloud_402_without_a_body_still_suggests_credits():
    message = errors.describe_exception(OllamaHTTPError(402), model=CLOUD)
    assert "credits" in message


def test_credit_text_in_any_response_is_recognised():
    message = errors.describe_exception(
        OllamaHTTPError(400, "payment required: add usage credits"), model=CLOUD
    )
    assert "credits" in message


def test_cloud_api_error_with_credit_text_suggests_credits():
    message = errors.describe_exception(
        OllamaAPIError("payment required: add credits"), model=CLOUD
    )
    assert "credits" in message


def test_local_403_keeps_the_loopback_explanation():
    message = errors.describe_exception(OllamaHTTPError(403, "forbidden"), model=LOCAL)
    assert "127.0.0.1" in message


def test_cloud_api_error_without_matching_text_stays_generic():
    message = errors.describe_exception(
        OllamaAPIError("model does not support images"), model=CLOUD
    )
    assert "Ollama could not answer" in message


def test_protocol_error_suggests_updating_ollama():
    message = errors.describe_exception(OllamaProtocolError("bad"), model=LOCAL)
    assert "up to date" in message


def test_capture_errors_pass_through_verbatim():
    message = errors.describe_exception(CaptureError("display gone"), model=LOCAL)
    assert message == "display gone"


def test_unknown_errors_name_the_type():
    message = errors.describe_exception(RuntimeError("boom"), model=LOCAL)
    assert "RuntimeError" in message
