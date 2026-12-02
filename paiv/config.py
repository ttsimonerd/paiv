"""paiv configuration: defaults, validation, atomic load/save.

The config holds only settings — never prompts, answers or screenshots.
Invalid values are replaced by defaults and reported through
``Config.warnings`` instead of crashing the app. Unknown keys (top-level and
nested) survive a load/save round trip so newer versions can add fields
without older code clobbering them.
"""

from __future__ import annotations

import copy
import json
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from . import paths

CONFIG_VERSION = 1
DEFAULT_MODEL = "qwen3-vl:4b-instruct"
DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"
DEFAULT_HOTKEY = "<ctrl>+<alt>+space"
DEFAULT_MAX_LONG_SIDE = 1600
DEFAULT_CAPTURE_FORMAT = "png"
DEFAULT_CAPTURE_MONITOR = "cursor"
DEFAULT_OPACITY = 0.97
DEFAULT_WIDTH = 620
DEFAULT_MAX_FOLLOWUPS = 6
DEFAULT_MAX_CONTEXT_TOKENS = 3_000
TEXT_CHARS_PER_TOKEN = 4

#: paiv only ever talks to a local Ollama. Anything else is rejected.
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
CAPTURE_FORMATS = ("png", "jpeg")
CAPTURE_MONITORS = ("cursor", "primary", "all")

_KNOWN_TOP_LEVEL = {
    "version",
    "model",
    "ollama_url",
    "hotkey",
    "capture",
    "ui",
    "context",
    "wizard_completed",
    "tray_coach_seen",
}
_KNOWN_CAPTURE = {"max_long_side", "format", "monitor"}
_KNOWN_UI = {"opacity", "width"}
_KNOWN_CONTEXT = {"max_followups", "max_tokens", "max_chars"}


@dataclass
class CaptureConfig:
    max_long_side: int = DEFAULT_MAX_LONG_SIDE
    format: str = DEFAULT_CAPTURE_FORMAT
    monitor: str = DEFAULT_CAPTURE_MONITOR
    extra: dict = field(default_factory=dict, repr=False)


@dataclass
class UiConfig:
    opacity: float = DEFAULT_OPACITY
    width: int = DEFAULT_WIDTH
    extra: dict = field(default_factory=dict, repr=False)


@dataclass
class ContextConfig:
    max_followups: int = DEFAULT_MAX_FOLLOWUPS
    max_tokens: int = DEFAULT_MAX_CONTEXT_TOKENS
    extra: dict = field(default_factory=dict, repr=False)


@dataclass
class Config:
    model: str = DEFAULT_MODEL
    ollama_url: str = DEFAULT_OLLAMA_URL
    hotkey: str = DEFAULT_HOTKEY
    capture: CaptureConfig = field(default_factory=CaptureConfig)
    ui: UiConfig = field(default_factory=UiConfig)
    context: ContextConfig = field(default_factory=ContextConfig)
    wizard_completed: bool = False
    tray_coach_seen: bool = False
    version: int = CONFIG_VERSION
    extra: dict = field(default_factory=dict, repr=False)
    warnings: list[str] = field(default_factory=list, repr=False, compare=False)

    def to_dict(self) -> dict:
        """Serialisable form: unknown keys first, known keys authoritative."""
        capture = copy.deepcopy(self.capture.extra)
        capture.update(
            {
                "max_long_side": self.capture.max_long_side,
                "format": self.capture.format,
                "monitor": self.capture.monitor,
            }
        )
        ui = copy.deepcopy(self.ui.extra)
        ui.update({"opacity": self.ui.opacity, "width": self.ui.width})
        context = copy.deepcopy(self.context.extra)
        context.update(
            {
                "max_followups": self.context.max_followups,
                "max_tokens": self.context.max_tokens,
            }
        )
        data = copy.deepcopy(self.extra)
        data.update(
            {
                "version": self.version,
                "model": self.model,
                "ollama_url": self.ollama_url,
                "hotkey": self.hotkey,
                "capture": capture,
                "ui": ui,
                "context": context,
                "wizard_completed": self.wizard_completed,
                "tray_coach_seen": self.tray_coach_seen,
            }
        )
        return data


def default_config() -> Config:
    return Config()


def normalize_ollama_url(value: str) -> str | None:
    """Return a canonical loopback URL, or ``None`` if it is not acceptable."""
    if not isinstance(value, str):
        return None
    raw = value.strip().rstrip("/")
    if not raw:
        return None
    parts = urlsplit(raw)
    if parts.scheme not in {"http", "https"}:
        return None
    if parts.hostname not in LOOPBACK_HOSTS:
        return None
    if parts.username or parts.password or parts.query or parts.fragment:
        return None
    if parts.path not in {"", "/"}:
        return None
    return urlunsplit((parts.scheme, parts.netloc, "", "", ""))


def load_config(path: Path | None = None) -> Config:
    """Load config from ``path`` (default: the real config file).

    A missing file is normal and yields defaults. A corrupt file also yields
    defaults, but with a warning so the caller can show and log it.
    """
    config_path = Path(path) if path is not None else paths.config_file()
    warnings: list[str] = []
    raw = _read_json(config_path, warnings)
    return config_from_dict(raw, warnings)


def config_from_dict(raw: object, warnings: list[str] | None = None) -> Config:
    """Validate an already-parsed config mapping."""
    warnings = [] if warnings is None else warnings
    if not isinstance(raw, dict):
        warnings.append("config must be a JSON object; using defaults")
        raw = {}
    else:
        raw = copy.deepcopy(raw)

    version = raw.get("version", CONFIG_VERSION)
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        warnings.append(f"version must be a positive integer; using {CONFIG_VERSION}")
        version = CONFIG_VERSION
    elif version > CONFIG_VERSION:
        warnings.append(
            f"config version {version} is newer than this paiv supports "
            f"({CONFIG_VERSION}); unknown settings were preserved"
        )

    capture_raw = raw.get("capture")
    if capture_raw is None:
        capture_raw = {}
    elif not isinstance(capture_raw, dict):
        warnings.append("capture must be a JSON object; using defaults")
        capture_raw = {}

    ui_raw = raw.get("ui")
    if ui_raw is None:
        ui_raw = {}
    elif not isinstance(ui_raw, dict):
        warnings.append("ui must be a JSON object; using defaults")
        ui_raw = {}

    context_raw = raw.get("context")
    if context_raw is None:
        context_raw = {}
    elif not isinstance(context_raw, dict):
        warnings.append("context must be a JSON object; using defaults")
        context_raw = {}

    wizard_completed = raw.get("wizard_completed", False)
    if not isinstance(wizard_completed, bool):
        warnings.append("wizard_completed must be true or false; assuming false")
        wizard_completed = False

    tray_coach_seen = raw.get("tray_coach_seen", False)
    if not isinstance(tray_coach_seen, bool):
        warnings.append("tray_coach_seen must be true or false; assuming false")
        tray_coach_seen = False

    max_tokens_raw = context_raw.get("max_tokens")
    if max_tokens_raw is None and "max_chars" in context_raw:
        legacy_chars = context_raw.get("max_chars")
        if (
            isinstance(legacy_chars, int)
            and not isinstance(legacy_chars, bool)
            and legacy_chars > 0
        ):
            max_tokens_raw = max(250, round(legacy_chars / TEXT_CHARS_PER_TOKEN))

    config = Config(
        version=version,
        model=_string_field(raw.get("model"), DEFAULT_MODEL, "model", warnings),
        ollama_url=_url_field(raw.get("ollama_url"), warnings),
        hotkey=_hotkey_field(raw.get("hotkey"), warnings),
        capture=CaptureConfig(
            max_long_side=_int_field(
                capture_raw.get("max_long_side"),
                DEFAULT_MAX_LONG_SIDE,
                480,
                4096,
                "capture.max_long_side",
                warnings,
            ),
            format=_choice_field(
                capture_raw.get("format"),
                CAPTURE_FORMATS,
                DEFAULT_CAPTURE_FORMAT,
                "capture.format",
                warnings,
            ),
            monitor=_choice_field(
                capture_raw.get("monitor"),
                CAPTURE_MONITORS,
                DEFAULT_CAPTURE_MONITOR,
                "capture.monitor",
                warnings,
            ),
            extra={k: v for k, v in capture_raw.items() if k not in _KNOWN_CAPTURE},
        ),
        ui=UiConfig(
            opacity=_float_field(ui_raw.get("opacity"), DEFAULT_OPACITY, 0.5, 1.0, "ui.opacity", warnings),
            width=_int_field(ui_raw.get("width"), DEFAULT_WIDTH, 380, 1600, "ui.width", warnings),
            extra={k: v for k, v in ui_raw.items() if k not in _KNOWN_UI},
        ),
        context=ContextConfig(
            max_followups=_int_field(
                context_raw.get("max_followups"),
                DEFAULT_MAX_FOLLOWUPS,
                1,
                50,
                "context.max_followups",
                warnings,
            ),
            max_tokens=_int_field(
                max_tokens_raw,
                DEFAULT_MAX_CONTEXT_TOKENS,
                250,
                50_000,
                "context.max_tokens",
                warnings,
            ),
            extra={k: v for k, v in context_raw.items() if k not in _KNOWN_CONTEXT},
        ),
        wizard_completed=wizard_completed,
        tray_coach_seen=tray_coach_seen,
        extra={k: v for k, v in raw.items() if k not in _KNOWN_TOP_LEVEL},
        warnings=warnings,
    )
    return config


def save_config(config: Config, path: Path | None = None) -> Path:
    """Write the config atomically with owner-only permissions."""
    config_path = Path(path) if path is not None else paths.config_file()
    paths.ensure_private_dir(config_path.parent)
    payload = json.dumps(config.to_dict(), indent=2, ensure_ascii=False) + "\n"

    fd, temp_name = tempfile.mkstemp(prefix=".config-", suffix=".tmp", dir=config_path.parent)
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        if os.name == "posix":
            os.chmod(temp_path, 0o600)
        os.replace(temp_path, config_path)
    except BaseException:
        temp_path.unlink(missing_ok=True)
        raise
    return config_path


def _read_json(path: Path, warnings: list[str]) -> object:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except OSError as exc:
        warnings.append(f"cannot read {path}: {type(exc).__name__}; using defaults")
        return {}
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        warnings.append(f"{path} is not valid JSON (line {exc.lineno}); using defaults")
        return {}


def _string_field(value: object, default: str, name: str, warnings: list[str]) -> str:
    if value is None:
        return default
    if not isinstance(value, str) or not value.strip():
        warnings.append(f"{name} must be a non-empty string; using {default!r}")
        return default
    return value.strip()


def _url_field(value: object, warnings: list[str]) -> str:
    if value is None:
        return DEFAULT_OLLAMA_URL
    normalized = normalize_ollama_url(value) if isinstance(value, str) else None
    if normalized is None:
        warnings.append(
            "ollama_url must be an http://127.0.0.1 URL (paiv never contacts "
            f"remote servers); using {DEFAULT_OLLAMA_URL}"
        )
        return DEFAULT_OLLAMA_URL
    return normalized


def _hotkey_field(value: object, warnings: list[str]) -> str:
    if value is None:
        return DEFAULT_HOTKEY
    if not isinstance(value, str):
        warnings.append(f"hotkey must be a string like '<ctrl>+<alt>+space'; using {DEFAULT_HOTKEY}")
        return DEFAULT_HOTKEY
    parts = [part.strip() for part in value.strip().split("+") if part.strip()]
    if len(parts) < 2:
        warnings.append(f"hotkey must combine at least two keys; using {DEFAULT_HOTKEY}")
        return DEFAULT_HOTKEY
    return "+".join(parts)


def _int_field(value: object, default: int, low: int, high: int, name: str, warnings: list[str]) -> int:
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int):
        warnings.append(f"{name} must be an integer; using {default}")
        return default
    if not low <= value <= high:
        warnings.append(f"{name} must be between {low} and {high}; using {default}")
        return default
    return value


def _float_field(
    value: object, default: float, low: float, high: float, name: str, warnings: list[str]
) -> float:
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        warnings.append(f"{name} must be a number; using {default}")
        return default
    number = float(value)
    if not low <= number <= high:
        warnings.append(f"{name} must be between {low} and {high}; using {default}")
        return default
    return number


def _choice_field(
    value: object, choices: tuple[str, ...], default: str, name: str, warnings: list[str]
) -> str:
    if value is None:
        return default
    if not isinstance(value, str) or value.strip().lower() not in choices:
        warnings.append(f"{name} must be one of {', '.join(choices)}; using {default!r}")
        return default
    return value.strip().lower()
