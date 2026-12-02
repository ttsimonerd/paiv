"""Command line entry point.

The default command starts paiv (or shows the overlay if it is already
running), which is what the desktop shortcut and the user both expect. `run`
starts only the daemon; `toggle` is the command Wayland users bind to a key.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Sequence

from . import __version__, config, hotkey, logging_setup, paths
from . import autostart as autostart_module
from .ipc import IPCError, is_running, send_command
from .wizard import ui
from .wizard import run_wizard

DAEMON_START_ATTEMPTS = 80
DAEMON_START_INTERVAL = 0.15


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="paiv",
        description="Local, private AI screen assistant. Nothing leaves this computer.",
    )
    parser.add_argument("--version", action="version", version=f"paiv {__version__}")
    subparsers = parser.add_subparsers(dest="command", metavar="command")

    setup = subparsers.add_parser("setup", help="install and configure paiv (safe to re-run)")
    setup.add_argument(
        "--yes",
        action="store_true",
        help="accept the recommended answer for every question",
    )
    setup.add_argument(
        "--skip-hotkey-test",
        action="store_true",
        help="save the shortcut without waiting for a key press",
    )

    subparsers.add_parser("run", help="start the overlay daemon (used by autostart)")
    subparsers.add_parser("toggle", help="show or hide the overlay (starts paiv if needed)")
    subparsers.add_parser("quit", help="stop the background daemon")
    subparsers.add_parser("doctor", help="check the install, Ollama, the model and privacy")

    change = subparsers.add_parser("config", help="show or change settings")
    change.add_argument("--model", metavar="NAME", help="vision model to use")
    change.add_argument("--hotkey", metavar="KEYS", help="e.g. ctrl+alt+space")
    change.add_argument(
        "--monitor",
        choices=config.CAPTURE_MONITORS,
        help="which screen to capture",
    )
    change.add_argument(
        "--max-long-side",
        type=int,
        metavar="PX",
        help="downscale screenshots longer than this (480–4096)",
    )
    change.add_argument("--opacity", type=float, help="overlay opacity (0.5–1.0)")
    change.add_argument("--width", type=int, help="overlay width in pixels (380–1600)")
    change.add_argument("--ollama-url", metavar="URL", help="local Ollama URL")

    auto = subparsers.add_parser("autostart", help="start paiv at login")
    auto.add_argument("--remove", action="store_true", help="stop starting paiv at login")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "setup":
        return _run_setup(yes=args.yes, skip_hotkey_test=args.skip_hotkey_test)
    if args.command == "run":
        return _run_daemon()
    if args.command == "toggle":
        return _toggle()
    if args.command == "quit":
        return _quit()
    if args.command == "doctor":
        return _doctor()
    if args.command == "config":
        return _change_config(args)
    if args.command == "autostart":
        return _autostart(remove=args.remove)
    return _default()


def _default() -> int:
    loaded = config.load_config()
    if not loaded.wizard_completed:
        return _run_setup(yes=False, skip_hotkey_test=False)
    return _toggle()


def _run_daemon() -> int:
    loaded = config.load_config()
    if not loaded.wizard_completed:
        print("paiv is not set up yet. Run `paiv setup` first.", file=sys.stderr)
        return 1
    try:
        from .ui.app import run_daemon
    except ImportError as exc:
        print(
            "The overlay is not available for this Python "
            f"({type(exc).__name__}). Run `paiv setup`, then use the launcher it prints.",
            file=sys.stderr,
        )
        return 1
    return run_daemon(loaded)


def _toggle() -> int:
    loaded = config.load_config()
    if not loaded.wizard_completed:
        print("paiv is not set up yet. Run `paiv setup` first.", file=sys.stderr)
        return 1
    try:
        logging_setup.setup_logging()
    except OSError:
        pass
    try:
        send_command("toggle", timeout=1.0)
        return 0
    except IPCError:
        pass

    if not _spawn_daemon():
        return 1

    for _ in range(DAEMON_START_ATTEMPTS):
        try:
            send_command("toggle", timeout=0.5)
            return 0
        except IPCError:
            time.sleep(DAEMON_START_INTERVAL)
    print(
        "paiv did not start. Run `paiv run` in a terminal to see the error, "
        "or `paiv doctor` to check the install.",
        file=sys.stderr,
    )
    return 1


def _spawn_daemon() -> bool:
    if paths.is_frozen():
        executable = str(paths.daemon_executable())
        return _popen_detached([executable, "run"], cwd=None, env=None)

    python = _daemon_python()
    try:
        probe = subprocess.run(
            [python, "-c", "import PySide6"],
            capture_output=True,
            text=True,
            timeout=30.0,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"Could not start paiv ({type(exc).__name__}).", file=sys.stderr)
        return False
    if probe.returncode != 0:
        print(
            "PySide6 is not installed for this Python. Run `paiv setup` to create "
            "paiv's environment.",
            file=sys.stderr,
        )
        return False

    root = str(Path(__file__).resolve().parents[1])
    env = os.environ.copy()
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = root + (os.pathsep + existing if existing else "")
    return _popen_detached([python, "-m", "paiv", "run"], cwd=root, env=env)


def _popen_detached(command: list[str], *, cwd: str | None, env: dict | None) -> bool:
    kwargs: dict = {
        "cwd": cwd,
        "env": env,
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "close_fds": True,
    }
    if os.name == "nt":
        kwargs["creationflags"] = 0x00000008  # DETACHED_PROCESS
    else:
        kwargs["start_new_session"] = True
    try:
        subprocess.Popen(command, **kwargs)
    except OSError as exc:
        print(f"Could not start paiv ({type(exc).__name__}).", file=sys.stderr)
        return False
    return True


def _daemon_python() -> str:
    from .wizard.install_python import venv_python_path

    candidate = venv_python_path(paths.venv_dir())
    return str(candidate) if candidate.is_file() else sys.executable


def _quit() -> int:
    try:
        send_command("quit", timeout=2.0)
    except IPCError:
        print("paiv is not running.")
        return 0
    print("paiv stopped.")
    return 0


def _doctor() -> int:
    from . import doctor

    return doctor.print_report(doctor.run_checks())


def _change_config(args: argparse.Namespace) -> int:
    loaded = config.load_config()
    changed = False

    if args.model is not None:
        name = args.model.strip()
        if not name:
            print("paiv: --model cannot be empty.", file=sys.stderr)
            return 2
        loaded.model = name
        changed = True

    if args.hotkey is not None:
        try:
            loaded.hotkey = hotkey.normalize_shortcut(args.hotkey)
        except hotkey.HotkeyError as exc:
            print(f"paiv: {exc}", file=sys.stderr)
            return 2
        changed = True

    if args.monitor is not None:
        loaded.capture.monitor = args.monitor
        changed = True

    if args.max_long_side is not None:
        if not 480 <= args.max_long_side <= 4096:
            print("paiv: --max-long-side must be between 480 and 4096.", file=sys.stderr)
            return 2
        loaded.capture.max_long_side = args.max_long_side
        changed = True

    if args.opacity is not None:
        if not 0.5 <= args.opacity <= 1.0:
            print("paiv: --opacity must be between 0.5 and 1.0.", file=sys.stderr)
            return 2
        loaded.ui.opacity = args.opacity
        changed = True

    if args.width is not None:
        if not 380 <= args.width <= 1600:
            print("paiv: --width must be between 380 and 1600.", file=sys.stderr)
            return 2
        loaded.ui.width = args.width
        changed = True

    if args.ollama_url is not None:
        normalized = config.normalize_ollama_url(args.ollama_url)
        if normalized is None:
            print(
                "paiv: --ollama-url must be a local http://127.0.0.1 URL.",
                file=sys.stderr,
            )
            return 2
        loaded.ollama_url = normalized
        changed = True

    for warning in loaded.warnings:
        print(f"paiv: {warning}", file=sys.stderr)

    if not changed:
        print(json.dumps(loaded.to_dict(), indent=2, ensure_ascii=False))
        return 0

    try:
        path = config.save_config(loaded)
    except OSError as exc:
        print(f"paiv: could not save the settings ({type(exc).__name__}).", file=sys.stderr)
        return 1
    print(f"Saved {path}")
    print("Restart paiv for the change to take effect: `paiv quit`, then `paiv`.")
    return 0


def _autostart(*, remove: bool) -> int:
    try:
        if remove:
            removed = autostart_module.disable()
            if removed:
                print("paiv will no longer start at login.")
            else:
                print("paiv was not set to start at login.")
            return 0
        path = autostart_module.enable()
    except autostart_module.AutostartError as exc:
        print(f"paiv: {exc}", file=sys.stderr)
        return 1
    print(f"paiv will start at login: {path}")
    print("Undo with `paiv autostart --remove`.")
    return 0


def _run_setup(*, yes: bool, skip_hotkey_test: bool) -> int:
    log_path = logging_setup.setup_logging()
    non_interactive = yes or not _stdin_is_tty()
    prompter = ui.Prompter(interactive=not non_interactive)
    if non_interactive and not yes:
        prompter.info("No terminal detected: using the recommended answer everywhere.")
        prompter.info(f"Log: {log_path}")

    result = run_wizard(
        prompter=prompter,
        non_interactive=non_interactive,
        verify_hotkey=not skip_hotkey_test,
    )
    return 0 if result.completed else 1


def _stdin_is_tty() -> bool:
    isatty = getattr(sys.stdin, "isatty", None)
    try:
        return bool(isatty and isatty())
    except (OSError, ValueError):
        return False


if __name__ == "__main__":
    raise SystemExit(main())
