"""Logging that is safe by construction.

Log records are built from a whitelist of field names whose values are short
scalars. Prompts, answers and image data are not among them, so there is no
code path that can write them to the log. Anything longer than
``MAX_FIELD_LENGTH`` is dropped rather than truncated — a truncated prompt is
still a leaked prompt.
"""

from __future__ import annotations

import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path

from . import paths

LOGGER_NAME = "paiv"
LOG_FORMAT = "%(asctime)s %(levelname)s %(message)s"
LOG_DATEFMT = "%Y-%m-%dT%H:%M:%S"

#: Only these field names may appear in a log line.
ALLOWED_FIELDS = frozenset(
    {
        "event",
        "model",
        "path",
        "status",
        "error_type",
        "duration_ms",
        "first_token_ms",
        "tokens",
        "tokens_per_second",
        "count",
        "bytes",
        "images",
        "version",
        "session",
        "backend",
        "step",
        "attempt",
    }
)

#: Longer values are presumed to be user content and are never written.
MAX_FIELD_LENGTH = 120

_OWNED_MARKER = "_paiv_handler"


def get_logger() -> logging.Logger:
    return logging.getLogger(LOGGER_NAME)


def setup_logging(
    log_file: Path | str | None = None,
    level: int = logging.INFO,
    max_bytes: int = 512 * 1024,
    backups: int = 3,
    console: bool = False,
) -> Path:
    """Configure the ``paiv`` logger and return the log file path.

    Safe to call more than once (wizard and daemon both do): previously
    installed paiv handlers are replaced, so records are never duplicated.
    """
    path = Path(log_file) if log_file is not None else paths.log_file()
    paths.ensure_private_dir(path.parent)

    logger = get_logger()
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    for handler in list(logger.handlers):
        if getattr(handler, _OWNED_MARKER, False):
            logger.removeHandler(handler)
            handler.close()

    formatter = logging.Formatter(LOG_FORMAT, datefmt=LOG_DATEFMT)

    file_handler = RotatingFileHandler(
        path, maxBytes=max_bytes, backupCount=backups, encoding="utf-8", delay=False
    )
    setattr(file_handler, _OWNED_MARKER, True)
    file_handler.setLevel(level)
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    if console:
        console_handler = logging.StreamHandler()
        setattr(console_handler, _OWNED_MARKER, True)
        console_handler.setLevel(level)
        console_handler.setFormatter(formatter)
        logger.addHandler(console_handler)

    if os.name == "posix":
        try:
            path.chmod(0o600)
        except OSError:
            pass
    return path


def log_event(
    event: str,
    *,
    level: int = logging.INFO,
    logger: logging.Logger | None = None,
    **fields: object,
) -> None:
    """Write one structured line, silently dropping unsafe fields."""
    target = logger if logger is not None else get_logger()
    event_text = _clean_scalar(event)
    parts = [f"event={event_text if event_text is not None else 'invalid-event'}"]
    dropped: list[str] = []

    for name in sorted(fields):
        if name not in ALLOWED_FIELDS or not _valid_field_name(name):
            dropped.append(name)
            continue
        cleaned = _clean_scalar(fields[name])
        if cleaned is None:
            dropped.append(name)
            continue
        parts.append(f"{name}={cleaned}")

    if dropped:
        parts.append("dropped=" + ",".join(sorted(set(dropped))))

    target.log(level, " ".join(parts))


def log_error(
    event: str,
    exc: BaseException,
    *,
    logger: logging.Logger | None = None,
    **fields: object,
) -> None:
    """Log an error type (and HTTP status if present), never its message."""
    payload = dict(fields)
    payload["error_type"] = type(exc).__name__
    status = getattr(exc, "status", None)
    if isinstance(status, int) and not isinstance(status, bool):
        payload["status"] = status
    log_event(event, level=logging.ERROR, logger=logger, **payload)


def _valid_field_name(name: str) -> bool:
    return bool(name) and name.replace("_", "").isalnum()


def _clean_scalar(value: object) -> str | None:
    """Render a short, single-line scalar; ``None`` means 'drop this field'."""
    if isinstance(value, str):
        # Newlines become spaces so a value can never forge an extra log line.
        text = " ".join(value.splitlines()).replace("\r", " ").replace("\t", " ")
        if len(text) > MAX_FIELD_LENGTH:
            return None
        return repr(text)
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    return None
