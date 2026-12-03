"""The daemon: one Qt application, one overlay, one tray icon, one IPC endpoint.

There is deliberately no main window and no taskbar entry. The tray icon is
the only persistent UI; the overlay, settings card and region selector are all
tool windows that appear only when needed.
"""

from __future__ import annotations

import os
import sys
import time

from PySide6.QtCore import QObject, QTimer
from PySide6.QtGui import QCursor

from .. import __version__, autostart, config as config_module
from .. import hotkey, ipc, logging_setup, platform as platform_module, models
from ..conversation import Conversation
from ..ollama_client import OllamaClient, OllamaError
from .coach import TrayCoach
from .icon import app_icon
from .region import RegionSelector
from .settings import SettingsWindow
from .theme import apply_theme
from .tray import TrayIcon
from .window import OverlayWindow
from .worker import RequestWorker

#: Let the compositor actually unmap the overlay before taking a screenshot.
CAPTURE_DELAY_MS = 160


def _print(message: str) -> None:
    """Informational output for a terminal; silent when launched by autostart."""
    try:
        if sys.stdout is not None and sys.stdout.isatty():
            print(message, flush=True)
    except (OSError, ValueError):
        pass


def run_daemon(cfg: config_module.Config) -> int:
    if not cfg.wizard_completed:
        print("paiv is not set up yet. Run `paiv setup` first.", file=sys.stderr)
        return 1

    env = platform_module.detect_environment()
    if env.session_type == "headless":
        print(
            "paiv needs a graphical desktop session (no DISPLAY/WAYLAND_DISPLAY found).",
            file=sys.stderr,
        )
        return 1

    try:
        from PySide6.QtWidgets import QApplication
    except ImportError:
        print(
            "PySide6 is not installed for this Python. Run `paiv setup` to create "
            "paiv's environment, then launch it through the printed launcher path.",
            file=sys.stderr,
        )
        return 1

    # Forward to an existing daemon before creating a second Qt application.
    try:
        ipc.send_command("toggle", timeout=0.8)
        return 0
    except ipc.IPCError:
        pass

    logging_setup.setup_logging()
    app = QApplication([sys.argv[0] if sys.argv else "paiv"])
    app.setApplicationName("paiv")
    app.setApplicationDisplayName("paiv")
    app.setWindowIcon(app_icon())
    app.setQuitOnLastWindowClosed(False)
    apply_theme(app)

    daemon = _Daemon(app, cfg, env)
    return daemon.start()


def _make_bridge():
    from PySide6.QtCore import QObject, Signal

    class Bridge(QObject):
        toggle = Signal()
        show = Signal()
        hide = Signal()
        quit = Signal()

    return Bridge()


class _Daemon(QObject):
    def __init__(self, app, cfg: config_module.Config, env: platform_module.Environment) -> None:
        super().__init__()
        self.app = app
        self.cfg = cfg
        self.env = env
        self.window = OverlayWindow(cfg)
        self.bridge = _make_bridge()
        self.client = OllamaClient(cfg.ollama_url)
        self.server = ipc.IPCServer(self._dispatch)
        self.lock = ipc.InstanceLock()
        self.listener: hotkey.HotkeyListener | None = None
        self.tray: TrayIcon | None = None
        self.coach: TrayCoach | None = None
        self.settings: SettingsWindow | None = None
        self.selector: RegionSelector | None = None
        self.worker: RequestWorker | None = None
        self.pending: tuple[str, tuple[int, int] | None, tuple[int, int, int, int] | None] | None = None
        self.conversation: Conversation | None = None
        self._last_prompt = ""
        self._region: tuple[int, int, int, int] | None = None
        self._shutting_down = False
        # Cancelled workers keep running until Ollama answers; hold a reference
        # so the QThread is not garbage-collected mid-run.
        self._retired: list[RequestWorker] = []

    # -- lifecycle ------------------------------------------------------

    def start(self) -> int:
        if not self.lock.acquire(timeout=2.0):
            # Another daemon is starting; hand the command over once it listens.
            for _ in range(30):
                try:
                    ipc.send_command("toggle", timeout=0.4)
                    return 0
                except ipc.IPCError:
                    time.sleep(0.1)
            print("paiv is already starting; try again in a moment.", file=sys.stderr)
            return 1

        # Check that the configured model is actually installed in Ollama.
        # Never silently assume it exists; Ollama may not have the tag (for
        # example after a manual `ollama run` of a different tag).
        # Cloud models run in Ollama's cloud and are not listed by `ollama list`,
        # so we skip the check for them — the user is expected to have signed in.
        try:
            if not models.is_cloud_model(self.cfg.model):
                if not self.client.has_model(self.cfg.model):
                    logging_setup.log_event("daemon.model_missing", model=self.cfg.model)
                    _print(
                        f"paiv: model {self.cfg.model!r} is not installed in Ollama. "
                        f"Run `paiv setup` or `ollama pull {self.cfg.model}`."
                    )
        except OllamaError as exc:
            logging_setup.log_error("daemon.model_check.error", exc)

        if models.is_cloud_model(self.cfg.model) and (
            platform_module.ollama_signed_in() is False
        ):
            logging_setup.log_event("daemon.cloud_not_signed_in", model=self.cfg.model)
            _print(
                f"paiv: {self.cfg.model!r} runs in Ollama's cloud; sign in with "
                "`ollama signin` on this machine before the first request."
            )

        try:
            self._connect()
            self.server.start()
            self._start_hotkey()
            self._start_tray()
            logging_setup.log_event(
                "daemon.start", model=self.cfg.model, backend=self.env.capture_backend
            )
            _print(
                f"paiv {__version__} is running. "
                f"{hotkey.describe_shortcut(self.cfg.hotkey)} opens the overlay; "
                "use the tray icon or `paiv quit` to stop it."
            )
            self.app.exec()
        finally:
            self._shutdown()
        return 0

    def _connect(self) -> None:
        self.window.submitted.connect(self._submit)
        self.window.cancelled.connect(self._cancel)
        self.window.region_requested.connect(self._request_region)
        self.window.retry_requested.connect(self._retry)
        self.window.context_cleared.connect(self._drop_conversation)
        self.bridge.toggle.connect(self._toggle)
        self.bridge.show.connect(self._show)
        self.bridge.hide.connect(self._cancel)
        self.bridge.quit.connect(self._quit)

    def _start_hotkey(self) -> None:
        if not self.env.supports_global_hotkey:
            logging_setup.log_event("hotkey.skipped", backend=self.env.capture_backend)
            _print(
                "Wayland: bind a desktop shortcut to `paiv toggle`; paiv cannot "
                "grab a global key there."
            )
            return
        try:
            listener = hotkey.HotkeyListener(self.cfg.hotkey, self.bridge.toggle.emit)
            listener.start()
        except hotkey.HotkeyListenerError as exc:
            logging_setup.log_error("hotkey.error", exc)
            print(
                f"paiv: the global shortcut could not be registered ({exc}). "
                "Use `paiv toggle` instead.",
                file=sys.stderr,
            )
            return
        self.listener = listener
        logging_setup.log_event("hotkey.start")

    def _start_tray(self) -> None:
        if not TrayIcon.is_available():
            logging_setup.log_event("tray.unavailable")
            _print("No system tray is available; use the hotkey or `paiv toggle`.")
            return
        tray = TrayIcon(
            self.cfg,
            can_region=self.env.capture_backend == platform_module.CAPTURE_BACKEND_MSS,
            autostart_enabled=autostart.is_enabled(),
        )
        tray.toggle_requested.connect(self._toggle)
        tray.region_requested.connect(self._request_region)
        tray.preset_requested.connect(self._preset_clicked)
        tray.settings_requested.connect(self._open_settings)
        tray.autostart_toggled.connect(self._set_autostart)
        tray.quit_requested.connect(self._quit)
        tray.show()
        self.tray = tray
        logging_setup.log_event("tray.start")
        if not self.cfg.tray_coach_seen:
            QTimer.singleShot(700, self._show_coach)

    def _show_coach(self) -> None:
        if (
            self._shutting_down
            or self.cfg.tray_coach_seen
            or self.tray is None
            or self.coach is not None
        ):
            return
        # The overlay may already be open (starting with `paiv` does that).
        # The coach is non-activating and sits at the bottom-right, so it can
        # still introduce the tray without covering the card or stealing focus.
        if (
            self.worker is not None
            or self.pending is not None
            or self.selector is not None
        ):
            return
        coach = TrayCoach(self.cfg)
        coach.dismissed.connect(self._dismiss_coach)
        coach.settings_requested.connect(self._open_settings)
        self.coach = coach
        coach.show_for()

    def _hide_coach(self) -> None:
        coach, self.coach = self.coach, None
        if coach is not None:
            coach.blockSignals(True)
            coach.hide()
            coach.deleteLater()

    def _dismiss_coach(self) -> None:
        if self.coach is None:
            return
        self._hide_coach()
        if self.cfg.tray_coach_seen:
            return
        self.cfg.tray_coach_seen = True
        try:
            config_module.save_config(self.cfg)
        except OSError as exc:
            logging_setup.log_error("config.save.error", exc)
        logging_setup.log_event("coach.dismissed")

    def _shutdown(self) -> None:
        self._shutting_down = True
        self._discard_selector()
        self._hide_coach()
        if self.settings is not None:
            self.settings.hide()
        if self.tray is not None:
            self.tray.hide()
        self._drop_conversation()
        worker, self.worker = self.worker, None
        self.pending = None
        if worker is not None:
            _stop_worker(worker)
        for retired in list(self._retired):
            _stop_worker(retired)
        self._retired.clear()
        if self.listener is not None:
            self.listener.stop()
            self.listener = None
        self.server.stop()
        self.lock.release()
        self.window.hide()
        logging_setup.log_event("daemon.stop")

    # -- commands -------------------------------------------------------

    def _dispatch(self, command: str) -> dict:
        if command == "ping":
            return {"pid": os.getpid(), "version": __version__}
        signals = {
            "toggle": self.bridge.toggle,
            "show": self.bridge.show,
            "hide": self.bridge.hide,
            "quit": self.bridge.quit,
        }
        signal = signals.get(command)
        if signal is None:
            raise ValueError("unknown command")
        signal.emit()
        return {"command": command}

    def _toggle(self) -> None:
        if self.pending is not None or self.selector is not None:
            return
        if self.window.isVisible():
            self._cancel()
        else:
            self._show()

    def _show(self, prompt: str = "") -> None:
        if self.selector is not None:
            return
        self._dismiss_coach()
        if self.settings is not None:
            self.settings.hide()
        if self.worker is not None:
            self.window.show_processing(self.cfg.model)
            return
        self._drop_conversation()
        self._region = None
        self.window.show_waiting(self.cfg.model, prompt)

    def _cancel(self) -> RequestWorker | None:
        self.pending = None
        self._region = None
        self._drop_conversation()
        self._discard_selector()
        worker, self.worker = self.worker, None
        if worker is not None:
            worker.cancel()
            if not worker.isFinished():
                self._retired.append(worker)
                worker.finished.connect(lambda w=worker: self._forget_worker(w))
        self.window.hide()
        self.window.reset()
        return worker

    def _forget_worker(self, worker: RequestWorker) -> None:
        try:
            self._retired.remove(worker)
        except ValueError:
            pass

    def _quit(self) -> None:
        self._discard_selector()
        self._hide_coach()
        if self.settings is not None:
            self.settings.hide()
        if self.tray is not None:
            self.tray.hide()
        worker = self._cancel()
        if worker is not None:
            _stop_worker(worker)
        self.app.quit()

    # -- request pipeline -----------------------------------------------

    def _submit(self, prompt: str) -> None:
        if self.worker is not None or self.pending is not None:
            return
        prompt = prompt.strip()
        if not prompt:
            return
        self._last_prompt = prompt

        if self.conversation is not None and self.conversation.model == self.cfg.model:
            if self.conversation.is_full:
                return
            try:
                messages = self.conversation.followup_messages(prompt)
            except RuntimeError:
                return
            self.window.prepare_followup(prompt)
            worker = RequestWorker(
                self.client,
                self.cfg.model,
                messages=messages,
            )
            self._start_worker(worker)
            return

        self._drop_conversation()
        self.window.prepare_question(prompt)
        self.window.hide()
        self.pending = (prompt, _cursor_position(), self._region)
        QTimer.singleShot(CAPTURE_DELAY_MS, self._begin_first_request)

    def _begin_first_request(self) -> None:
        pending, self.pending = self.pending, None
        if pending is None:
            return
        prompt, cursor, region = pending
        worker = RequestWorker(
            self.client,
            self.cfg.model,
            prompt,
            setting=self.cfg.capture.monitor,
            cursor=cursor,
            region=region,
            max_long_side=self.cfg.capture.max_long_side,
            image_format=self.cfg.capture.format,
        )
        self._start_worker(worker)

    def _start_worker(self, worker: RequestWorker) -> None:
        worker.captured.connect(self._on_captured)
        worker.chunk.connect(self._on_chunk)
        worker.finished_ok.connect(self._on_finished)
        worker.failed.connect(self._on_failed)
        worker.finished.connect(self._on_worker_finished)
        worker.finished.connect(worker.deleteLater)
        self.worker = worker
        worker.start()

    def _is_current(self) -> bool:
        return self.sender() is self.worker

    def _on_captured(self, image: bytes) -> None:
        if not self._is_current():
            return
        self.conversation = Conversation.start(
            self.cfg.model,
            self._last_prompt,
            image,
            max_followups=self.cfg.context.max_followups,
            max_tokens=self.cfg.context.max_tokens,
        )
        self.window.show_processing(self.cfg.model)

    def _on_chunk(self, text: str) -> None:
        if not self._is_current():
            return
        self.window.append_chunk(text)

    def _on_finished(self, stats, answer: str) -> None:
        if not self._is_current():
            return
        if self.conversation is not None:
            if self.conversation.pending is not None:
                self.conversation.accept_followup_answer(answer)
            else:
                self.conversation.accept_first_answer(answer)
        full = self.conversation is not None and self.conversation.is_full
        self.window.finish_answer(
            stats,
            can_follow_up=self.conversation is not None,
            context_full=full,
            followups_left=(
                self.conversation.followups_left
                if self.conversation is not None
                else None
            ),
            tokens_left=(
                self.conversation.tokens_left
                if self.conversation is not None
                else None
            ),
            budget_low=(
                self.conversation.budget_low
                if self.conversation is not None
                else False
            ),
        )

    def _on_failed(self, message: str) -> None:
        if not self._is_current():
            return
        self._drop_conversation()
        self.window.show_error(message)

    def _on_worker_finished(self) -> None:
        if self.sender() is self.worker:
            self.worker = None

    def _retry(self) -> None:
        if self.worker is not None or self.pending is not None:
            return
        if self._last_prompt:
            self._submit(self._last_prompt)

    def _preset_clicked(self, prompt: str) -> None:
        if self.worker is not None or self.pending is not None:
            return
        if self.window.isVisible():
            self.window.fill_prompt(prompt)
        else:
            self._show(prompt)

    # -- conversation ---------------------------------------------------

    def _drop_conversation(self) -> None:
        if self.conversation is not None:
            self.conversation.cancel()
            self.conversation = None

    # -- region selection -----------------------------------------------

    def _request_region(self) -> None:
        self._dismiss_coach()
        if self.env.capture_backend != platform_module.CAPTURE_BACKEND_MSS:
            self.window.show_error(
                "Region capture works on X11 and Windows. On Wayland paiv captures "
                "the whole desktop."
            )
            return
        if self.worker is not None or self.pending is not None or self.selector is not None:
            return
        self._drop_conversation()
        self._region = None
        was_visible = self.window.isVisible()
        if self.settings is not None:
            self.settings.hide()
        self.window.hide()
        selector = RegionSelector()
        self.selector = selector
        selector.selected.connect(self._region_selected)
        selector.cancelled.connect(lambda: self._region_cancelled(was_visible))
        selector.start()

    def _region_selected(self, rect) -> None:
        self.selector = None
        if self._shutting_down:
            return
        self._region = (rect.x(), rect.y(), rect.width(), rect.height())
        self._drop_conversation()
        self.window.show_waiting(self.cfg.model)
        self.window.begin_region_hint(rect.width(), rect.height())
        self.window.focus_prompt()

    def _region_cancelled(self, was_visible: bool) -> None:
        self.selector = None
        if self._shutting_down or not was_visible:
            return
        if self.worker is None and self.pending is None:
            self.window.show_waiting(self.cfg.model)

    def _discard_selector(self) -> None:
        selector, self.selector = self.selector, None
        if selector is not None:
            selector.blockSignals(True)
            selector.cancel()

    # -- settings -------------------------------------------------------

    def _installed_models(self) -> list[str]:
        names: list[str] = []
        try:
            client = OllamaClient(self.cfg.ollama_url, timeout=4.0)
            names = [model.name for model in client.list_models()]
        except OllamaError:
            pass
        if self.cfg.model not in names:
            names.insert(0, self.cfg.model)
        return names

    def _open_settings(self) -> None:
        self._dismiss_coach()
        if self.worker is not None or self.pending is not None:
            return
        if self.settings is None:
            self.settings = SettingsWindow()
            self.settings.saved.connect(self._apply_settings)
        self._discard_selector()
        self._drop_conversation()
        self._region = None
        self.window.hide()
        self.window.reset()
        self.settings.open_for(self.cfg, self._installed_models(), autostart.is_enabled())

    def _apply_settings(self, values: dict) -> None:
        settings = self.settings
        if settings is None:
            return
        model = str(values.get("model", "")).strip()
        if not model:
            settings.apply_result(False, "Choose a model.")
            return
        try:
            new_hotkey = hotkey.normalize_shortcut(values.get("hotkey", ""))
        except hotkey.HotkeyError as exc:
            settings.apply_result(False, str(exc))
            return
        monitor = values.get("monitor")
        if monitor not in config_module.CAPTURE_MONITORS:
            settings.apply_result(False, "Choose a screen to capture.")
            return
        try:
            max_followups = int(
                values.get("max_followups", self.cfg.context.max_followups)
            )
            max_tokens = int(values.get("max_tokens", self.cfg.context.max_tokens))
        except (TypeError, ValueError):
            settings.apply_result(False, "Enter a whole number for each context limit.")
            return
        if not 1 <= max_followups <= 50:
            settings.apply_result(False, "Follow-ups must be between 1 and 50.")
            return
        if not 250 <= max_tokens <= 50_000:
            settings.apply_result(False, "Text tokens must be between 250 and 50,000.")
            return

        old_model = self.cfg.model
        old_hotkey = self.cfg.hotkey
        if new_hotkey != old_hotkey:
            ok, message = self._replace_hotkey(new_hotkey)
            if not ok:
                settings.apply_result(False, message)
                return

        self.cfg.model = model
        self.cfg.hotkey = new_hotkey
        self.cfg.capture.monitor = monitor
        self.cfg.context.max_followups = max_followups
        self.cfg.context.max_tokens = max_tokens
        try:
            config_module.save_config(self.cfg)
        except OSError as exc:
            settings.apply_result(
                False, f"Could not save the settings ({type(exc).__name__})."
            )
            return

        if old_model != model:
            self._drop_conversation()

        autostart_error = ""
        wanted = bool(values.get("autostart"))
        if wanted != autostart.is_enabled():
            try:
                if wanted:
                    autostart.enable()
                else:
                    autostart.disable()
            except autostart.AutostartError as exc:
                autostart_error = str(exc)
        if self.tray is not None:
            self.tray.set_autostart(autostart.is_enabled())
        if autostart_error:
            settings.apply_result(False, f"Saved, but autostart failed: {autostart_error}")
        else:
            settings.apply_result(True, "Saved.")

    def _set_autostart(self, enabled: bool) -> None:
        try:
            if enabled:
                autostart.enable()
            else:
                autostart.disable()
        except autostart.AutostartError as exc:
            if self.tray is not None:
                self.tray.set_autostart(autostart.is_enabled())
                self.tray.show_message("paiv", str(exc))
            return
        if self.tray is not None:
            self.tray.set_autostart(autostart.is_enabled())

    def _replace_hotkey(self, new_hotkey: str) -> tuple[bool, str]:
        if not self.env.supports_global_hotkey:
            return True, ""
        old = self.listener
        if old is not None:
            old.stop()
            self.listener = None
        try:
            listener = hotkey.HotkeyListener(new_hotkey, self.bridge.toggle.emit)
            listener.start()
        except hotkey.HotkeyListenerError as exc:
            if old is not None:
                try:
                    restored = hotkey.HotkeyListener(
                        self.cfg.hotkey, self.bridge.toggle.emit
                    )
                    restored.start()
                    self.listener = restored
                except hotkey.HotkeyListenerError:
                    logging_setup.log_event("hotkey.restore.failed")
            return False, f"That shortcut could not be registered ({exc})."
        self.listener = listener
        return True, ""


def _cursor_position() -> tuple[int, int] | None:
    point = QCursor.pos()
    return int(point.x()), int(point.y())


def _stop_worker(worker: RequestWorker) -> None:
    worker.cancel()
    if worker.wait(3000):
        return
    # Ollama may still be generating; the process is going away anyway.
    worker.terminate()
    worker.wait(1000)
