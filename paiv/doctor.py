"""`paiv doctor`: check the install, the service, the model and privacy.

Checks are read-only. A failed check gets a concrete next command in ``hint``;
warnings never make the command fail, so a machine without an autostart entry
or a running daemon is still healthy.
"""

from __future__ import annotations

import re
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence

from . import config as config_module
from . import hotkey, ipc, logging_setup, models, paths, platform as platform_module
from .ollama_client import OllamaClient, OllamaError
from .wizard import checks as wizard_checks
from .wizard import install_python

LOG_LINE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2} "
    r"(DEBUG|INFO|WARNING|ERROR|CRITICAL) "
    r"event=(?:'[^']*'|[A-Za-z0-9_.-]+)( [a-z_]+=[^\s]+)*$"
)
LOG_FIELD = re.compile(r" ([a-z_]+)=")
ALLOWED_LOG_FIELDS = logging_setup.ALLOWED_FIELDS | {"dropped"}
MAX_LOG_LINE = 500

STATUS_OK = "ok"
STATUS_WARN = "warn"
STATUS_FAIL = "fail"
STATUS_SKIP = "skip"


@dataclass(frozen=True)
class Check:
    name: str
    status: str
    detail: str
    hint: str = ""


def run_checks(
    cfg: config_module.Config | None = None,
    *,
    env: platform_module.Environment | None = None,
    client: OllamaClient | None = None,
    log_path: Path | str | None = None,
    venv_python: Path | str | None = None,
    python_version: tuple[int, int, int] | None = None,
    import_probe: Callable[[str], tuple[bool, str]] | None = None,
    monitor_lister: Callable[[], list] | None = None,
    which: Callable[[str], str | None] = shutil.which,
) -> list[Check]:
    loaded = config_module.load_config() if cfg is None else cfg
    environment = platform_module.detect_environment() if env is None else env
    ollama = client if client is not None else OllamaClient(loaded.ollama_url)
    version = python_version if python_version is not None else tuple(sys.version_info[:3])
    os_checks: list[Check] = []

    reason = wizard_checks.support_reason(version)
    if reason is None:
        os_checks.append(Check("python", STATUS_OK, f"Python {_version_text(version)}"))
    else:
        os_checks.append(
            Check(
                "python",
                STATUS_FAIL,
                reason,
                "Run `paiv setup` with a supported Python: it picks the right one for the GUI.",
            )
        )

    if venv_python is None and paths.is_frozen():
        os_checks.append(
            Check("environment", STATUS_OK, "packaged build: GUI packages are bundled")
        )
        interpreter = None
    else:
        interpreter = (
            Path(venv_python)
            if venv_python is not None
            else install_python.venv_python_path(paths.venv_dir())
        )
    if interpreter is not None and not interpreter.is_file():
        os_checks.append(
            Check(
                "environment",
                STATUS_FAIL,
                f"no environment at {paths.venv_dir()}",
                "Run `paiv setup` to create paiv's private environment.",
            )
        )
    elif interpreter is not None:
        probe = import_probe if import_probe is not None else install_python.verify_imports
        ready, detail = probe(str(interpreter))
        if ready:
            os_checks.append(Check("environment", STATUS_OK, f"PySide6 {detail} in {interpreter}"))
        else:
            os_checks.append(
                Check(
                    "environment",
                    STATUS_FAIL,
                    f"dependencies do not import ({detail})",
                    "Re-run `paiv setup`; it repairs the environment.",
                )
            )

    if loaded.warnings:
        os_checks.append(
            Check(
                "config",
                STATUS_WARN,
                "; ".join(loaded.warnings)[:240],
                "paiv uses defaults for those values; fix them with `paiv config`.",
            )
        )
    else:
        os_checks.append(Check("config", STATUS_OK, str(paths.config_file())))

    try:
        ollama_version = ollama.version()
    except OllamaError as exc:
        os_checks.append(
            Check(
                "ollama",
                STATUS_FAIL,
                f"not reachable at {loaded.ollama_url} ({type(exc).__name__})",
                "Start Ollama (open the Ollama app, or run `ollama serve`).",
            )
        )
        os_checks.append(Check("model", STATUS_SKIP, "not checked: Ollama is down"))
    else:
        os_checks.append(Check("ollama", STATUS_OK, f"version {ollama_version} at {loaded.ollama_url}"))
        if models.is_cloud_model(loaded.model):
            if platform_module.ollama_signed_in() is False:
                os_checks.append(
                    Check(
                        "model",
                        STATUS_WARN,
                        f"{loaded.model} is a cloud model and Ollama is not signed in",
                        "Run `ollama signin` on this machine, then check the tag "
                        "with `ollama run <tag>`.",
                    )
                )
            else:
                os_checks.append(
                    Check(
                        "model",
                        STATUS_OK,
                        f"{loaded.model} (cloud model; needs Ollama usage credits)",
                    )
                )
        else:
            try:
                installed = ollama.has_model(loaded.model)
            except OllamaError as exc:
                os_checks.append(
                    Check("model", STATUS_WARN, f"could not check ({type(exc).__name__})")
                )
            else:
                if installed:
                    os_checks.append(Check("model", STATUS_OK, loaded.model))
                else:
                    os_checks.append(
                        Check(
                            "model",
                            STATUS_FAIL,
                            f"{loaded.model} is not installed",
                            f"Run `ollama pull {loaded.model}`, or `paiv setup`.",
                        )
                    )

    os_checks.append(_capture_check(environment, monitor_lister, which))
    os_checks.append(_hotkey_check(loaded, environment))
    os_checks.append(_daemon_check())
    os_checks.append(_log_check(log_path))
    return os_checks


def _capture_check(
    env: platform_module.Environment,
    monitor_lister: Callable[[], list] | None,
    which: Callable[[str], str | None],
) -> Check:
    if env.capture_backend == platform_module.CAPTURE_BACKEND_MSS:
        lister = monitor_lister if monitor_lister is not None else platform_module.list_monitors
        try:
            monitors = lister()
        except platform_module.PlatformError as exc:
            return Check(
                "capture",
                STATUS_FAIL,
                str(exc),
                "Make sure the desktop session is running and `paiv setup` finished.",
            )
        if not monitors:
            return Check("capture", STATUS_WARN, "no monitors reported")
        return Check("capture", STATUS_OK, f"mss - {len(monitors)} monitor(s)")
    if env.capture_backend == platform_module.CAPTURE_BACKEND_PORTAL:
        available = [tool for tool in ("grim", "gnome-screenshot", "spectacle") if which(tool)]
        if available:
            return Check(
                "capture",
                STATUS_OK,
                "Wayland - uses " + ", ".join(available),
            )
        return Check(
            "capture",
            STATUS_FAIL,
            "Wayland - no screenshot helper found",
            "Install grim (wlroots), gnome-screenshot (GNOME) or spectacle (KDE).",
        )
    return Check("capture", STATUS_FAIL, "no capture backend in this session")


def _hotkey_check(cfg: config_module.Config, env: platform_module.Environment) -> Check:
    try:
        shortcut = hotkey.parse_shortcut(cfg.hotkey)
    except hotkey.HotkeyError as exc:
        return Check("hotkey", STATUS_FAIL, str(exc), "Set one with `paiv config --hotkey \"ctrl+alt+space\"`.")
    if env.supports_global_hotkey:
        return Check("hotkey", STATUS_OK, f"{shortcut.canonical} (parsed; not grabbed by doctor)")
    return Check(
        "hotkey",
        STATUS_WARN,
        "Wayland: paiv cannot grab a global hotkey",
        "Bind a desktop shortcut to `paiv toggle`.",
    )


def _daemon_check() -> Check:
    endpoint = ipc.read_endpoint()
    if endpoint is None:
        return Check("daemon", STATUS_WARN, "not running", "Start it with `paiv`.")
    if not ipc.is_running(timeout=0.5):
        return Check("daemon", STATUS_WARN, "stale control file (not answering)", "Run `paiv` again.")
    pid = f"pid {endpoint.pid}" if endpoint.pid else "pid unknown"
    return Check("daemon", STATUS_OK, f"running on 127.0.0.1:{endpoint.port} ({pid})")


def _log_check(log_path: Path | str | None) -> Check:
    target = Path(log_path) if log_path is not None else paths.log_file()
    try:
        lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
    except FileNotFoundError:
        return Check("logs", STATUS_OK, "no log yet")
    except OSError as exc:
        return Check("logs", STATUS_WARN, f"could not read the log ({type(exc).__name__})")
    bad = [
        number
        for number, line in enumerate(lines, start=1)
        if line.strip() and not _log_line_is_safe(line)
    ]
    if bad:
        return Check(
            "logs",
            STATUS_FAIL,
            f"{len(bad)} line(s) do not match the no-content format (first: line {bad[0]})",
            f"Remove {target} and report this: the log must never contain prompts or answers.",
        )
    return Check("logs", STATUS_OK, f"{len(lines)} line(s) contain no request content")


def print_report(checks: Sequence[Check], stream=None) -> int:
    output = stream if stream is not None else sys.stdout
    for check in checks:
        print(f"[{check.status:4}] {check.name:11} {check.detail}", file=output)
        if check.hint and check.status in {STATUS_WARN, STATUS_FAIL}:
            print(f"          -> {check.hint}", file=output)
    failures = sum(1 for check in checks if check.status == STATUS_FAIL)
    print(file=output)
    if failures:
        print(f"{failures} check(s) failed.", file=output)
        return 1
    print("All checks passed.", file=output)
    return 0


def _log_line_is_safe(line: str) -> bool:
    if len(line) > MAX_LOG_LINE or not LOG_LINE.match(line):
        return False
    return set(LOG_FIELD.findall(line)) <= ALLOWED_LOG_FIELDS


def _version_text(version: tuple[int, int, int]) -> str:
    return ".".join(str(part) for part in version)
