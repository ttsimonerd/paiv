from __future__ import annotations

import logging
import os
import stat

from paiv import logging_setup


def read_log(path):
    for handler in logging_setup.get_logger().handlers:
        handler.flush()
    return path.read_text(encoding="utf-8")


def test_setup_creates_private_log_file(tmp_path):
    path = logging_setup.setup_logging(tmp_path / "logs" / "paiv.log")
    assert path.exists()
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700


def test_whitelisted_fields_are_written(tmp_path):
    path = logging_setup.setup_logging(tmp_path / "paiv.log")
    logging_setup.log_event("submit", model="qwen3-vl:2b-instruct", duration_ms=12)
    text = read_log(path)
    assert "event='submit'" in text
    assert "model='qwen3-vl:2b-instruct'" in text
    assert "duration_ms=12" in text


def test_unknown_fields_are_dropped(tmp_path):
    path = logging_setup.setup_logging(tmp_path / "paiv.log")
    logging_setup.log_event("submit", prompt="What is on my screen?", model="m")
    text = read_log(path)
    assert "What is on my screen?" not in text
    assert "screen" not in text
    assert "dropped=prompt" in text


def test_long_values_are_dropped_not_truncated(tmp_path):
    path = logging_setup.setup_logging(tmp_path / "paiv.log")
    secret = "s3cr3t-" * 40
    logging_setup.log_event("submit", model=secret)
    text = read_log(path)
    assert "s3cr3t" not in text
    assert "dropped=model" in text


def test_newlines_cannot_forge_log_lines(tmp_path):
    path = logging_setup.setup_logging(tmp_path / "paiv.log")
    logging_setup.log_event("submit\nevent=forged", model="m")
    records = [line for line in read_log(path).splitlines() if line.strip()]
    assert len(records) == 1
    assert "event='submit event=forged'" in records[0]
    assert records[0].count("event=") == 2  # the forged text stays inside the quoted value


def test_setup_twice_does_not_duplicate_records(tmp_path):
    path = tmp_path / "paiv.log"
    logging_setup.setup_logging(path)
    logging_setup.setup_logging(path)
    logging_setup.log_event("once")
    assert read_log(path).count("event='once'") == 1


def test_log_error_writes_type_and_status_not_message(tmp_path):
    path = logging_setup.setup_logging(tmp_path / "paiv.log")

    class Boom(RuntimeError):
        status = 503

    logging_setup.log_error("request", Boom("secret prompt text"))
    text = read_log(path)
    assert "error_type='Boom'" in text
    assert "status=503" in text
    assert "secret prompt text" not in text


def test_rotation_creates_backup(tmp_path):
    path = logging_setup.setup_logging(tmp_path / "paiv.log", max_bytes=300, backups=1)
    for index in range(12):
        logging_setup.log_event("event", attempt=index, duration_ms=index)
    read_log(path)
    assert (tmp_path / "paiv.log.1").exists()


def test_error_level_is_honoured(tmp_path):
    path = logging_setup.setup_logging(tmp_path / "paiv.log", level=logging.WARNING)
    logging_setup.log_event("debug-noise", level=logging.DEBUG)
    logging_setup.log_event("still-here", level=logging.WARNING)
    text = read_log(path)
    assert "debug-noise" not in text
    assert "still-here" in text
