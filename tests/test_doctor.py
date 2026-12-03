from __future__ import annotations

from pathlib import Path

from paiv import config, doctor, platform as platform_module
from paiv.ollama_client import OllamaConnectionError

ENV = platform_module.Environment(
    os_name="linux",
    session_type="x11",
    capture_backend=platform_module.CAPTURE_BACKEND_MSS,
    supports_global_hotkey=True,
    display=":0",
    total_ram_gb=16.0,
)


class FakeClient:
    def __init__(self, *, up: bool = True, model: bool = True) -> None:
        self.up = up
        self.model = model

    def version(self) -> str:
        if not self.up:
            raise OllamaConnectionError("down")
        return "0.34.2"

    def has_model(self, name: str) -> bool:
        return self.model


def make_config() -> config.Config:
    loaded = config.default_config()
    loaded.wizard_completed = True
    return loaded


def check(checks, name: str):
    return next(item for item in checks if item.name == name)


def healthy_checks(tmp_path: Path, **overrides):
    python = tmp_path / "python"
    python.write_text("", encoding="utf-8")
    arguments = {
        "env": ENV,
        "client": FakeClient(),
        "log_path": tmp_path / "paiv.log",
        "venv_python": python,
        "python_version": (3, 12, 3),
        "import_probe": lambda path: (True, "6.12.1"),
        "monitor_lister": lambda: [object(), object()],
    }
    arguments.update(overrides)
    cfg = arguments.pop("cfg", None) or make_config()
    return doctor.run_checks(cfg, **arguments)


def test_healthy_machine_has_no_failures(tmp_path):
    checks = healthy_checks(tmp_path)
    assert not [item for item in checks if item.status == doctor.STATUS_FAIL]
    assert check(checks, "python").status == doctor.STATUS_OK
    assert check(checks, "environment").status == doctor.STATUS_OK
    assert check(checks, "ollama").status == doctor.STATUS_OK
    assert check(checks, "model").status == doctor.STATUS_OK
    assert check(checks, "capture").detail.startswith("mss")
    assert check(checks, "logs").status == doctor.STATUS_OK


def test_missing_model_is_a_failure(tmp_path):
    checks = healthy_checks(tmp_path, client=FakeClient(model=False))
    assert check(checks, "model").status == doctor.STATUS_FAIL
    assert "ollama pull" in check(checks, "model").hint


def test_ollama_down_skips_the_model_check(tmp_path):
    checks = healthy_checks(tmp_path, client=FakeClient(up=False))
    assert check(checks, "ollama").status == doctor.STATUS_FAIL
    assert check(checks, "model").status == doctor.STATUS_SKIP


def test_packaged_build_does_not_require_a_venv(tmp_path, monkeypatch):
    monkeypatch.setattr(doctor.paths, "is_frozen", lambda: True)
    checks = healthy_checks(tmp_path, venv_python=None)
    environment = check(checks, "environment")
    assert environment.status == doctor.STATUS_OK
    assert "bundled" in environment.detail


def test_missing_environment_is_a_failure(tmp_path):
    checks = healthy_checks(tmp_path, venv_python=tmp_path / "missing-python")
    assert check(checks, "environment").status == doctor.STATUS_FAIL
    assert "paiv setup" in check(checks, "environment").hint


def test_python_version_is_checked(tmp_path):
    checks = healthy_checks(tmp_path, python_version=(3, 14, 0))
    assert check(checks, "python").status == doctor.STATUS_FAIL


def test_config_warnings_are_surfaced(tmp_path):
    loaded = make_config()
    loaded.warnings = ["capture.format must be one of png, jpeg; using 'png'"]
    checks = healthy_checks(tmp_path, cfg=loaded)
    config_check = check(checks, "config")
    assert config_check.status == doctor.STATUS_WARN
    assert "capture.format" in config_check.detail


def test_wayland_without_helper_fails(tmp_path):
    wayland = platform_module.Environment(
        os_name="linux",
        session_type="wayland",
        capture_backend=platform_module.CAPTURE_BACKEND_PORTAL,
        supports_global_hotkey=False,
        display="wayland-0",
        total_ram_gb=16.0,
    )
    checks = healthy_checks(tmp_path, env=wayland, which=lambda name: None)
    assert check(checks, "capture").status == doctor.STATUS_FAIL
    assert check(checks, "hotkey").status == doctor.STATUS_WARN


def test_log_with_a_disallowed_field_fails(tmp_path):
    log = tmp_path / "paiv.log"
    log.write_text(
        "2026-12-02T10:00:00 INFO event=request.start model='qwen3-vl:4b-instruct'\n"
        "2026-12-02T10:00:01 INFO event=request.start prompt=secret\n",
        encoding="utf-8",
    )
    checks = healthy_checks(tmp_path, log_path=log)
    logs = check(checks, "logs")
    assert logs.status == doctor.STATUS_FAIL
    assert "line 2" in logs.detail


def test_log_privacy_accepts_the_real_format(tmp_path):
    log = tmp_path / "paiv.log"
    log.write_text(
        "2026-12-02T10:00:00 INFO event='ollama.chat.done' model='qwen3-vl:4b-instruct' "
        "duration_ms=1234 first_token_ms=900 tokens=42 tokens_per_second=8.1\n"
        "2026-12-02T10:00:02 INFO event=request.start model='x' dropped=prompt\n",
        encoding="utf-8",
    )
    checks = healthy_checks(tmp_path, log_path=log)
    assert check(checks, "logs").status == doctor.STATUS_OK


def test_print_report_is_safe_for_windows_code_pages(tmp_path):
    import io

    checks = healthy_checks(tmp_path, client=FakeClient(model=False))
    stream = io.StringIO()
    doctor.print_report(checks, stream)
    stream.getvalue().encode("cp1252")  # must not raise UnicodeEncodeError


def test_print_report_exit_code_and_output(tmp_path, capsys):
    checks = healthy_checks(tmp_path)
    assert doctor.print_report(checks) == 0
    output = capsys.readouterr().out
    assert "[ok  ]" in output
    assert "All checks passed." in output

    broken = healthy_checks(tmp_path, client=FakeClient(model=False))
    assert doctor.print_report(broken) == 1
    assert "check(s) failed." in capsys.readouterr().out


def test_cloud_model_is_ok_when_signed_in(tmp_path, monkeypatch):
    monkeypatch.setattr(platform_module, "ollama_signed_in", lambda *a, **k: True)
    cfg = make_config()
    cfg.model = "gemma4:31b-cloud"
    checks = healthy_checks(tmp_path, cfg=cfg)
    model = check(checks, "model")
    assert model.status == doctor.STATUS_OK
    assert "cloud" in model.detail


def test_cloud_model_warns_when_ollama_is_not_signed_in(tmp_path, monkeypatch):
    monkeypatch.setattr(platform_module, "ollama_signed_in", lambda *a, **k: False)
    cfg = make_config()
    cfg.model = "gemma4:31b-cloud"
    checks = healthy_checks(tmp_path, cfg=cfg)
    model = check(checks, "model")
    assert model.status == doctor.STATUS_WARN
    assert "ollama signin" in model.hint
