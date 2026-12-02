from __future__ import annotations

import json
import os
import stat

import pytest

from paiv import config


def write_config(path, payload):
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_defaults_match_architecture(tmp_path):
    loaded = config.load_config(tmp_path / "missing.json")
    assert loaded.model == "qwen3-vl:4b-instruct"
    assert loaded.ollama_url == "http://127.0.0.1:11434"
    assert loaded.hotkey == "<ctrl>+<alt>+space"
    assert loaded.capture.max_long_side == 1600
    assert loaded.capture.format == "png"
    assert loaded.capture.monitor == "cursor"
    assert loaded.ui.opacity == 0.97
    assert loaded.ui.width == 620
    assert loaded.context.max_followups == 6
    assert loaded.context.max_tokens == 3_000
    assert loaded.wizard_completed is False
    assert loaded.tray_coach_seen is False
    assert loaded.version == 1
    assert loaded.warnings == []


def test_missing_file_is_not_an_error(tmp_path):
    loaded = config.load_config(tmp_path / "nope" / "config.json")
    assert loaded.to_dict()["model"] == config.DEFAULT_MODEL


def test_loads_valid_values(tmp_path):
    path = write_config(
        tmp_path / "config.json",
        {
            "version": 1,
            "model": "qwen3-vl:2b-instruct",
            "ollama_url": "http://localhost:11434",
            "hotkey": "<ctrl>+<shift>+k",
            "capture": {"max_long_side": 1280, "format": "jpeg", "monitor": "primary"},
            "ui": {"opacity": 0.9, "width": 800},
            "wizard_completed": True,
        },
    )
    loaded = config.load_config(path)
    assert loaded.model == "qwen3-vl:2b-instruct"
    assert loaded.ollama_url == "http://localhost:11434"
    assert loaded.hotkey == "<ctrl>+<shift>+k"
    assert loaded.capture.max_long_side == 1280
    assert loaded.capture.format == "jpeg"
    assert loaded.capture.monitor == "primary"
    assert loaded.ui.opacity == 0.9
    assert loaded.ui.width == 800
    assert loaded.wizard_completed is True
    assert loaded.warnings == []


def test_context_budget_is_validated(tmp_path):
    path = write_config(
        tmp_path / "config.json",
        {"context": {"max_followups": 0, "max_tokens": 10}},
    )
    loaded = config.load_config(path)
    assert loaded.context.max_followups == 6
    assert loaded.context.max_tokens == 3_000
    assert any("context.max_followups" in warning for warning in loaded.warnings)
    assert any("context.max_tokens" in warning for warning in loaded.warnings)


def test_legacy_character_budget_migrates_to_tokens(tmp_path):
    path = write_config(tmp_path / "config.json", {"context": {"max_chars": 5_000}})
    loaded = config.load_config(path)
    assert loaded.context.max_tokens == 1_250

    config.save_config(loaded, path)
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["context"]["max_tokens"] == 1_250
    assert "max_chars" not in saved["context"]


def test_unknown_keys_survive_round_trip(tmp_path):
    path = write_config(
        tmp_path / "config.json",
        {
            "model": "qwen3-vl:4b-instruct",
            "future_flag": True,
            "capture": {"max_long_side": 1200, "future_capture": "keep-me"},
            "ui": {"future_ui": [1, 2, 3]},
            "context": {"max_followups": 3, "future_context": "keep-me"},
            "hotkey": "ctrl+alt+k",
        },
    )
    loaded = config.load_config(path)
    loaded.model = "qwen3-vl:2b-instruct"
    config.save_config(loaded, path)

    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["future_flag"] is True
    assert saved["capture"]["future_capture"] == "keep-me"
    assert saved["ui"]["future_ui"] == [1, 2, 3]
    assert saved["context"]["future_context"] == "keep-me"
    assert saved["context"]["max_followups"] == 3
    assert saved["model"] == "qwen3-vl:2b-instruct"
    assert "extra" not in saved
    assert "warnings" not in saved


def test_hotkey_is_normalised(tmp_path):
    path = write_config(tmp_path / "config.json", {"hotkey": " ctrl + alt + k "})
    assert config.load_config(path).hotkey == "ctrl+alt+k"


@pytest.mark.parametrize(
    ("payload", "field", "expected"),
    [
        ({"model": 123}, "model", config.DEFAULT_MODEL),
        ({"model": "   "}, "model", config.DEFAULT_MODEL),
        ({"hotkey": "space"}, "hotkey", config.DEFAULT_HOTKEY),
        ({"wizard_completed": "yes"}, "wizard_completed", False),
        ({"tray_coach_seen": "yes"}, "tray_coach_seen", False),
        ({"capture": {"max_long_side": 99}}, "max_long_side", 1600),
        ({"capture": {"max_long_side": 99999}}, "max_long_side", 1600),
        ({"capture": {"max_long_side": "1600"}}, "max_long_side", 1600),
        ({"capture": {"format": "bmp"}}, "format", "png"),
        ({"capture": {"monitor": "second"}}, "monitor", "cursor"),
        ({"ui": {"opacity": 1.7}}, "opacity", 0.97),
        ({"ui": {"width": True}}, "width", 620),
    ],
)
def test_invalid_values_fall_back_with_warning(tmp_path, payload, field, expected):
    path = write_config(tmp_path / "config.json", payload)
    loaded = config.load_config(path)
    assert getattr(loaded, field, None) == expected or getattr(
        loaded.capture, field, getattr(loaded.ui, field, None)
    ) == expected
    assert loaded.warnings, f"expected a warning for {payload}"
    assert field in " ".join(loaded.warnings)


def test_remote_ollama_url_is_rejected(tmp_path):
    path = write_config(tmp_path / "config.json", {"ollama_url": "http://192.168.1.20:11434"})
    loaded = config.load_config(path)
    assert loaded.ollama_url == config.DEFAULT_OLLAMA_URL
    assert any("ollama_url" in warning for warning in loaded.warnings)


@pytest.mark.parametrize(
    "url",
    [
        "https://ollama.example.com",
        "ftp://127.0.0.1:11434",
        "http://user:pass@127.0.0.1:11434",
        "http://127.0.0.1:11434/some/path",
        "",
    ],
)
def test_normalize_ollama_url_rejects_non_local_or_odd_urls(url):
    assert config.normalize_ollama_url(url) is None


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("http://127.0.0.1:11434", "http://127.0.0.1:11434"),
        ("http://127.0.0.1:11434/", "http://127.0.0.1:11434"),
        (" http://localhost:11434 ", "http://localhost:11434"),
        ("http://[::1]:11434", "http://[::1]:11434"),
    ],
)
def test_normalize_ollama_url_accepts_loopback(url, expected):
    assert config.normalize_ollama_url(url) == expected


def test_corrupt_json_falls_back_with_warning(tmp_path):
    path = tmp_path / "config.json"
    path.write_text("{not json", encoding="utf-8")
    loaded = config.load_config(path)
    assert loaded.model == config.DEFAULT_MODEL
    assert any("not valid JSON" in warning for warning in loaded.warnings)


def test_non_object_json_falls_back(tmp_path):
    path = tmp_path / "config.json"
    path.write_text('["a", "b"]', encoding="utf-8")
    loaded = config.load_config(path)
    assert loaded.model == config.DEFAULT_MODEL
    assert any("JSON object" in warning for warning in loaded.warnings)


def test_newer_config_version_is_preserved_with_warning(tmp_path):
    path = write_config(tmp_path / "config.json", {"version": 99, "future_flag": 1})
    loaded = config.load_config(path)
    assert loaded.version == 99
    assert loaded.extra == {"future_flag": 1}
    assert any("newer" in warning for warning in loaded.warnings)


def test_save_is_atomic_and_leaves_no_temp_files(tmp_path):
    path = tmp_path / "cfg" / "config.json"
    config.save_config(config.default_config(), path)
    config.save_config(config.load_config(path), path)
    leftovers = [entry.name for entry in path.parent.iterdir() if not entry.name.endswith(".json")]
    assert leftovers == []
    assert json.loads(path.read_text(encoding="utf-8"))["version"] == 1


@pytest.mark.skipif(os.name != "posix", reason="POSIX permissions only")
def test_saved_config_is_owner_only(tmp_path):
    path = tmp_path / "cfg" / "config.json"
    config.save_config(config.default_config(), path)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700


def test_save_keeps_defaults_serialisable(tmp_path):
    path = tmp_path / "config.json"
    config.save_config(config.default_config(), path)
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved == {
        "version": 1,
        "model": "qwen3-vl:4b-instruct",
        "ollama_url": "http://127.0.0.1:11434",
        "hotkey": "<ctrl>+<alt>+space",
        "capture": {"max_long_side": 1600, "format": "png", "monitor": "cursor"},
        "ui": {"opacity": 0.97, "width": 620},
        "context": {"max_followups": 6, "max_tokens": 3_000},
        "wizard_completed": False,
        "tray_coach_seen": False,
    }


def test_config_from_dict_does_not_mutate_input():
    raw = {"capture": {"future": "x"}, "future_flag": True}
    config.config_from_dict(raw)
    assert raw == {"capture": {"future": "x"}, "future_flag": True}
