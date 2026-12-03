"""The install wizard: detect, install, verify, then write the config.

Re-running is the normal way to fix or change anything, so every step first
checks whether it is already satisfied and says so instead of doing the work
again. The config is written once, at the end, so a cancelled setup never
changes the user's settings.

Text is deliberately plain: this runs before PySide6 or any other dependency
exists, and before the user has a working install at all.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .. import config as config_module
from .. import hotkey, logging_setup, models, paths, platform as platform_module
from ..ollama_client import OllamaClient, OllamaError
from . import checks, install_ollama, install_python, ui

SETUP_STEPS = 6
HOTKEY_TEST_SECONDS = 20.0
HOTKEY_ATTEMPTS = 3

_PIP_LINE_PREFIXES = (
    "Collecting ",
    "Installing collected",
    "Successfully installed",
    "ERROR:",
    "WARNING: Retrying",
)


class WizardAbort(RuntimeError):
    """Setup stopped; the message is written for the user, not a traceback."""



@dataclass
class WizardResult:
    completed: bool
    config: config_module.Config
    config_path: Path | None
    reason: str = ""


class Wizard:
    def __init__(
        self,
        *,
        prompter: ui.Prompter | None = None,
        env: platform_module.Environment | None = None,
        client: OllamaClient | None = None,
        config_path: Path | str | None = None,
        non_interactive: bool = False,
        verify_hotkey: bool = True,
        project_root: Path | str | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.p = prompter if prompter is not None else ui.Prompter()
        self.env = env if env is not None else platform_module.detect_environment()
        self.config_path = Path(config_path) if config_path is not None else paths.config_file()
        self.client = client if client is not None else OllamaClient()
        self.non_interactive = non_interactive
        self.verify_hotkey = verify_hotkey and not non_interactive
        self.sleep = sleep
        self.project_root = (
            Path(project_root)
            if project_root is not None
            else Path(__file__).resolve().parents[2]
        )

        self.cfg = config_module.load_config(self.config_path)
        self.venv = self.config_path.parent / "venv"
        self.venv_python: Path | None = None
        self.launcher: Path | None = None
        self.ollama: install_ollama.OllamaStatus | None = None
        self.python: checks.PythonCandidate | None = None
        self.model = self.cfg.model
        self.hotkey = self.cfg.hotkey
        self.hotkey_verified = False
        self.saved_path: Path | None = None
        self.stage = "start"
        self.on_wayland = False

    # -- flow -----------------------------------------------------------

    def run(self) -> WizardResult:
        try:
            self._welcome()
            self._step_computer()
            self._step_ollama()
            self._step_python()
            self._step_model()
            self._step_hotkey()
            self._step_save()
            self._summary()
            return WizardResult(True, self.cfg, self.saved_path)
        except WizardAbort as exc:
            self.p.write()
            self.p.fail(str(exc))
            logging_setup.log_event("wizard.stop", step=self.stage)
            return WizardResult(False, self.cfg, None, str(exc))
        except KeyboardInterrupt:
            self.p.write()
            self.p.warn("Setup cancelled; your settings were not saved.")
            logging_setup.log_event("wizard.stop", step=self.stage, status="cancelled")
            return WizardResult(False, self.cfg, None, "cancelled")

    # -- 1: this computer ------------------------------------------------

    def _welcome(self) -> None:
        self.p.title("paiv setup — local AI screen assistant")
        self.p.plain("Everything runs on this computer: no saved history.")
        self.p.plain("paiv only talks to Ollama on 127.0.0.1 and keeps no history.")
        self.p.plain(
            "Cloud models from Ollama are also supported after signing in with `ollama signin`."
        )
        if self.non_interactive:
            self.p.write()
            self.p.info("Unattended run: every question takes its recommended answer.")

    def _step_computer(self) -> None:
        self.stage = "computer"
        self.p.step(1, SETUP_STEPS, "Checking this computer")

        names = {"linux": "Linux", "windows": "Windows", "macos": "macOS"}
        details = [names.get(self.env.os_name, self.env.os_name)]
        if self.env.os_name == "linux":
            details.append(self.env.session_type.upper())
        self.p.info("System      " + " · ".join(details))
        if self.env.total_ram_gb is not None:
            self.p.info(f"Memory      {self.env.total_ram_gb:g} GB")
        self.p.info(f"Settings    {self.config_path}")

        if self.env.os_name not in {"linux", "windows"}:
            raise WizardAbort(
                "paiv supports Linux and Windows today; macOS is not supported yet."
            )
        if not checks.has_graphical_session(self.env):
            raise WizardAbort(
                "No desktop session was found. Run `paiv setup` from a normal desktop "
                "terminal, not over SSH or in a bare console."
            )

        for note in self.env.notes:
            self.p.warn(note)
        if self.env.needs_portal_capture:
            self.on_wayland = True

        if self.cfg.warnings:
            for warning in self.cfg.warnings:
                self.p.warn(f"Existing settings: {warning}")
        if self.config_path.exists() and not self.cfg.warnings:
            self.p.info("Existing settings found; anything already installed will be skipped.")
        if self.env.total_ram_gb is not None and self.env.total_ram_gb < 6.0:
            self.p.warn("Less than 6 GB of memory: even the smallest model will be slow.")

    # -- 2: Ollama -------------------------------------------------------

    def _step_ollama(self) -> None:
        self.stage = "ollama"
        self.p.step(2, SETUP_STEPS, "Ollama (the local model server)")

        status = install_ollama.status(self.client)
        if not status.running:
            if status.binary:
                self.p.warn("Ollama is installed but is not answering.")
                guidance = install_ollama.start_guidance(self.env)
            else:
                self.p.warn("Ollama is not installed.")
                guidance = install_ollama.install_guidance(self.env)
            for line in guidance:
                self.p.bullet(line)

            if self.non_interactive:
                raise WizardAbort(
                    "Ollama is not running, so paiv has nothing to ask. Start Ollama, "
                    "then run `paiv setup` again."
                )

            self.p.write()
            self.p.info("Do that now, then come back to this window.")
            for _ in range(3):
                if not self.p.ask_yes_no("Check again now?", default=True):
                    raise WizardAbort("Setup stopped before changing anything.")
                status = install_ollama.wait_until_running(
                    self.client, attempts=5, delay=2.0, sleep=self.sleep
                )
                if status.running:
                    break
                self.p.warn("Still no answer from Ollama.")
            if not status.running:
                self.p.write()
                for line in guidance:
                    self.p.bullet(line)
                raise WizardAbort(
                    "Ollama is still not answering, so setup stopped. Nothing was changed."
                )

        self.ollama = status
        self.p.ok(f"Ollama {status.version} is running")
        if status.models:
            self.p.info(f"Models      {len(status.models)} already downloaded")
        else:
            self.p.info("Models      none yet — you will pick one next")

    # -- 3: Python environment -------------------------------------------

    def _step_python(self) -> None:
        self.stage = "python"
        self.p.step(3, SETUP_STEPS, "Python environment")
        if paths.is_frozen():
            self.p.ok("Packaged build: the GUI packages are bundled; nothing to install.")
            self.venv_python = paths.app_executable()
            self.launcher = paths.daemon_executable()
            self.p.info(f"Launcher    {self.launcher}")
            return
        self.p.info(f"paiv needs Python {checks.SUPPORTED_PYTHON_RANGE} for PySide6.")

        candidates = checks.discover_interpreters()
        supported = [candidate for candidate in candidates if candidate.supported]
        for candidate in candidates:
            label = f"Python {candidate.version_text}  {candidate.path}"
            if candidate.supported:
                self.p.ok(label)
            else:
                self.p.dim(f"  {label} — {candidate.reason}")

        if not supported:
            self.p.write()
            self.p.warn(f"No usable Python ({checks.SUPPORTED_PYTHON_RANGE}) was found.")
            for line in checks.python_install_hint(os_name=self.env.os_name):
                self.p.bullet(line)
            raise WizardAbort("Setup stopped until a supported Python is installed.")

        if len(supported) == 1:
            chosen = supported[0]
            self.p.info(f"Using Python {chosen.version_text} at {chosen.path}")
        else:
            choices = [
                ui.Choice(
                    value=candidate.path,
                    label=f"Python {candidate.version_text}",
                    detail=candidate.path,
                )
                for candidate in supported
            ]
            picked = self.p.choose("Which Python should paiv use?", choices, default=0)
            chosen = next(c for c in supported if c.path == picked.value)
            self.p.info(f"Using Python {chosen.version_text} at {chosen.path}")
        self.python = chosen

        self.venv_python = install_python.venv_python_path(self.venv)
        if self.venv_python.exists():
            existing = checks.probe_python_version((str(self.venv_python),))
            same_python = existing is not None and existing[:2] == chosen.version[:2]
            if same_python:
                ready, version = install_python.verify_imports(str(self.venv_python))
                if ready:
                    self.p.ok(f"Dependencies already installed (PySide6 {version})")
                    self.launcher = install_python.write_launcher(
                        str(self.venv_python),
                        install_python.launcher_path(self.venv),
                        self.project_root,
                    )
                    self.p.info(f"Launcher    {self.launcher}")
                    return
                self.p.warn("The environment is incomplete; reinstalling its packages.")
            else:
                self.p.warn("The environment uses a different Python; rebuilding it.")

        self.p.info("Creating paiv's private Python environment…")
        try:
            self.venv_python = install_python.create_venv(chosen.command, self.venv)
        except install_python.InstallError as exc:
            raise WizardAbort(str(exc)) from None

        self.p.info("Installing PySide6, mss, Pillow and pynput (about 130 MB, one time).")
        try:
            install_python.install_packages(str(self.venv_python), on_line=self._pip_line)
        except install_python.InstallError as exc:
            raise WizardAbort(str(exc)) from None

        ready, version = install_python.verify_imports(str(self.venv_python))
        if not ready:
            raise WizardAbort(
                f"The packages installed but could not be imported ({version}). "
                "Run `paiv setup` again."
            )
        self.p.ok(f"PySide6 {version} and the other packages are installed.")

        self.launcher = install_python.write_launcher(
            str(self.venv_python),
            install_python.launcher_path(self.venv),
            self.project_root,
        )
        self.p.info(f"Launcher    {self.launcher}")

    def _pip_line(self, _stream: str, line: str) -> None:
        if any(line.startswith(prefix) for prefix in _PIP_LINE_PREFIXES):
            self.p.dim(f"    {line}")

    # -- 4: model --------------------------------------------------------

    def _step_model(self) -> None:
        self.stage = "model"
        self.p.step(4, SETUP_STEPS, "Vision model")

        installed = {
            models.normalize_model_name(name) for name in (self.ollama.models if self.ollama else ())
        }
        # Warn clearly when the configured model is not actually installed.
        # Never silently assume it exists; the user may have set a tag that
        # Ollama does not have (e.g. a typo or a different tag pulled by hand).
        if (
            self.cfg.model
            and not models.is_cloud_model(self.cfg.model)
            and models.normalize_model_name(self.cfg.model) not in installed
        ):
            self.p.warn(
                f"Your configured model {self.cfg.model!r} is not installed in Ollama. "
                f"It will be offered for download below, or run "
                f"`ollama pull {self.cfg.model}` first."
            )
        recommended = models.recommend_model(self.env.total_ram_gb)
        catalog = list(models.catalog())
        # Add cloud models to the catalog
        catalog.extend(models.get_cloud_models())
        if (
            models.find_model(self.cfg.model) is None
            and models.normalize_model_name(self.cfg.model) in installed
        ):
            catalog.append(
                models.VisionModel(
                    name=self.cfg.model,
                    label=self.cfg.model,
                    disk_gb=0.0,
                    ram_gb=0.0,
                    min_ram_gb=0.0,
                    note="The model already selected in your settings.",
                )
            )

        choices = [
            ui.Choice(
                value=entry.name,
                label=entry.label,
                detail=self._model_detail(entry, installed),
            )
            for entry in catalog
        ]
        default = self._default_model_index(catalog, recommended.name)
        picked = self.p.choose("Which model should paiv use?", choices, default=default)
        self.model = picked.value
        entry = next(option for option in catalog if option.name == picked.value)

        if models.normalize_model_name(entry.name) in installed:
            self.p.ok(f"{entry.label} is already downloaded.")
            return

        # Cloud models don't need to be downloaded - they're accessed via Ollama's cloud
        if models.is_cloud_model(entry.name):
            self.p.info(
                f"{entry.label} runs in Ollama's cloud. "
                "Make sure you are signed in with `ollama signin`."
            )
            if platform_module.ollama_signed_in() is False:
                self.p.warn(
                    "Ollama does not look signed in on this machine yet. Run "
                    f"`ollama signin`, then `ollama run {entry.name} \"hello\"` to check."
                )
            if not self.p.ask_yes_no(
                f"Use {entry.label} now?", default=True
            ):
                raise WizardAbort("Setup stopped before selecting the model.")
            self.p.ok(f"{entry.label} is ready (cloud).")
            return

        free = checks.free_disk_gb(self.config_path.parent)
        if entry.disk_gb and free is not None and free < entry.disk_gb + 1.0:
            self.p.warn(
                f"Only {free:g} GB of disk space is free and this model needs "
                f"{entry.disk_gb:g} GB."
            )
            if not self.p.ask_yes_no("Download it anyway?", default=False):
                raise WizardAbort("Setup stopped before downloading the model.")

        warning = models.free_ram_warning(entry, self.env.total_ram_gb)
        if warning:
            self.p.warn(warning)
        if not self.p.ask_yes_no(
            f"Download {entry.label} now ({entry.disk_gb:g} GB)?", default=True
        ):
            raise WizardAbort("Setup stopped before downloading the model.")

        self.p.info("Ollama downloads it from ollama.com; paiv itself sends nothing anywhere.")
        line = ui.ProgressLine(self.p, "Downloading")
        tracker = ui.PullTracker()
        try:
            for progress in self.client.pull_model(self.model):
                line.update(tracker.update(progress), tracker.detail())
                if progress.done:
                    break
            line.finish()
        except OllamaError as exc:
            line.finish("failed")
            raise WizardAbort(
                f"Downloading the model failed ({type(exc).__name__}). Check the internet "
                "connection and run `paiv setup` again."
            ) from None

        if not self.client.has_model(self.model):
            raise WizardAbort(
                "Ollama did not report the model as installed after the download. "
                "Run `paiv setup` again."
            )
        self.p.ok(f"{entry.label} is ready.")

    @staticmethod
    def _model_detail(entry: models.VisionModel, installed: set[str]) -> str:
        facts = [entry.name]
        if models.normalize_model_name(entry.name) in installed:
            facts.append("already available")
        elif entry.disk_gb:
            facts.append(f"{entry.disk_gb:g} GB download")
        else:
            facts.append("cloud model")
        if entry.ram_gb:
            facts.append(f"about {entry.ram_gb:g} GB memory")
        return " · ".join(facts) + f"\n     {entry.note}"

    def _default_model_index(self, catalog: list[models.VisionModel], recommended: str) -> int:
        configured = models.normalize_model_name(self.cfg.model)
        for index, entry in enumerate(catalog):
            if models.normalize_model_name(entry.name) == configured:
                return index
        wanted = models.normalize_model_name(recommended)
        for index, entry in enumerate(catalog):
            if models.normalize_model_name(entry.name) == wanted:
                return index
        return 0

    # -- 5: hotkey -------------------------------------------------------

    def _step_hotkey(self) -> None:
        self.stage = "hotkey"
        self.p.step(5, SETUP_STEPS, "Global hotkey")
        self.p.info(f"Shortcut    {hotkey.describe_shortcut(self.hotkey)}")

        if not self.env.supports_global_hotkey:
            self._wayland_hotkey()
            return

        if self.p.interactive:
            while True:
                answer = self.p.ask(
                    "Press Enter to keep it, or type a new shortcut (e.g. ctrl+alt+k)",
                    default=self.hotkey,
                )
                try:
                    self.hotkey = hotkey.normalize_shortcut(answer)
                    break
                except hotkey.HotkeyError as exc:
                    self.p.warn(str(exc))
        else:
            try:
                self.hotkey = hotkey.normalize_shortcut(self.hotkey)
            except hotkey.HotkeyError:
                self.hotkey = config_module.DEFAULT_HOTKEY
                self.p.warn("The saved shortcut was invalid; using the default instead.")

        if not self.verify_hotkey:
            self.p.dim("  Unattended run: skipping the press test; the shortcut is unverified.")
            return

        if paths.is_frozen():
            self.p.dim(
                "  Packaged build: open paiv after setup to test the shortcut; "
                "it is saved as unverified."
            )
            return

        for attempt in range(1, HOTKEY_ATTEMPTS + 1):
            self.p.write()
            self.p.info(
                f"Press {hotkey.describe_shortcut(self.hotkey)} now — "
                f"waiting {int(HOTKEY_TEST_SECONDS)} seconds."
            )
            result = checks.probe_shortcut(
                str(self.venv_python),
                self.project_root,
                self.hotkey,
                timeout=HOTKEY_TEST_SECONDS,
            )
            if result.matched:
                self.hotkey_verified = True
                self.p.ok(f"{hotkey.describe_shortcut(self.hotkey)} reached paiv.")
                return
            if result.reason == "unavailable":
                self.p.warn(f"Could not test the shortcut on this system ({result.detail}).")
                self.p.dim("  It is saved, but unverified. If it does nothing, another app may own it.")
                return

            self.p.warn("That shortcut did not reach paiv. Another program or the desktop may be using it.")
            if attempt == HOTKEY_ATTEMPTS or not self.p.ask_yes_no(
                "Try a different shortcut?", default=True
            ):
                self.p.warn("Saved without verification. Run `paiv setup` again to test it later.")
                return
            while True:
                answer = self.p.ask("New shortcut", default=self.hotkey)
                try:
                    self.hotkey = hotkey.normalize_shortcut(answer)
                    break
                except hotkey.HotkeyError as exc:
                    self.p.warn(str(exc))

    def _wayland_hotkey(self) -> None:
        self.on_wayland = True
        self.p.warn("Wayland does not let an app capture a global shortcut.")
        self.p.info("Bind one in your desktop settings instead:")
        for line in checks.wayland_shortcut_hint():
            self.p.bullet(line)
        command = f"{self.launcher} toggle" if self.launcher else "paiv toggle"
        self.p.bullet(f"Command:  {command}")
        self.p.write()
        self.p.dim("  That command shows and hides the overlay; keep the shortcut you just bound.")
        self.hotkey_verified = False

    # -- 6: save and finish ----------------------------------------------

    def _step_save(self) -> None:
        self.stage = "save"
        self.p.step(6, SETUP_STEPS, "Saving settings")
        self.cfg.model = self.model
        self.cfg.hotkey = self.hotkey
        self.cfg.wizard_completed = True
        try:
            self.saved_path = config_module.save_config(self.cfg, self.config_path)
        except OSError as exc:
            raise WizardAbort(
                f"Could not write {self.config_path} ({type(exc).__name__})."
            ) from None
        self.p.ok(f"Saved {self.saved_path}")
        logging_setup.log_event(
            "wizard.complete", model=self.model, backend=self.env.capture_backend
        )

    def _summary(self) -> None:
        if self.hotkey_verified:
            hotkey_state = "verified"
        elif self.on_wayland:
            hotkey_state = "bind it in your desktop settings"
        else:
            hotkey_state = "not verified"

        self.p.write()
        self.p.title("Setup complete")
        self.p.info(f"Model       {self.model}")
        self.p.info(f"Hotkey      {hotkey.describe_shortcut(self.hotkey)} ({hotkey_state})")
        if self.launcher is not None:
            self.p.info(f"Launcher    {self.launcher}")
        self.p.info(f"Settings    {self.saved_path}")
        self.p.info(f"Logs        {paths.log_file()}")
        self.p.write()
        if self.launcher is not None:
            self.p.plain(f"Try it:  {self.launcher}")
        self.p.write()
        if models.is_cloud_model(self.model):
            self.p.dim("  Cloud models need usage credits: https://ollama.com/plans.")
        if self.env.total_ram_gb is not None and self.env.total_ram_gb < 8.0:
            self.p.dim("  Expect slow answers on this machine; the smallest model helps.")
        else:
            self.p.dim("  On a CPU-only machine expect 20–55 seconds for the first answer.")
        if self.on_wayland:
            self.p.dim(
                "  Wayland: screenshots use grim, gnome-screenshot or spectacle and capture "
                "the whole desktop."
            )
        self.p.dim(
            "  Start paiv with the launcher above; `paiv autostart` starts it at login."
        )


def run_wizard(**kwargs) -> WizardResult:
    return Wizard(**kwargs).run()