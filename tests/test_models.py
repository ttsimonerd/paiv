from __future__ import annotations

import pytest

from paiv import models
from paiv.config import DEFAULT_MODEL


def test_catalog_is_unique_and_complete():
    names = [model.name for model in models.catalog()]
    assert len(names) == len(set(names))
    assert names[0] == DEFAULT_MODEL, "the default must be offered first"
    for model in models.catalog():
        assert model.label and model.note
        assert model.disk_gb > 0
        assert model.ram_gb > 0
        assert model.min_ram_gb > 0


def test_find_model_returns_catalog_entry():
    found = models.find_model("qwen3-vl:2b-instruct")
    assert found is not None
    assert found.name == "qwen3-vl:2b-instruct"


def test_find_model_unknown_returns_none():
    assert models.find_model("someone/random:latest") is None


def test_normalize_model_name_adds_latest_when_missing():
    assert models.normalize_model_name("llama3") == "llama3:latest"
    assert models.normalize_model_name("llama3:8b") == "llama3:8b"
    assert models.normalize_model_name("ns/repo:q4") == "ns/repo:q4"


@pytest.mark.parametrize(
    ("ram", "expected"),
    [
        (64.0, "qwen3-vl:8b-instruct"),
        (32.0, "qwen3-vl:8b-instruct"),
        (16.0, "qwen3-vl:4b-instruct"),
        (14.8, "qwen3-vl:4b-instruct"),
        (8.0, "qwen3-vl:2b-instruct"),
        (4.0, "qwen3-vl:2b-instruct"),
    ],
)
def test_recommendation_follows_memory(ram, expected):
    assert models.recommend_model(ram).name == expected


def test_recommendation_without_memory_is_the_default():
    assert models.recommend_model(None).name == DEFAULT_MODEL


def test_low_headroom_warns():
    model = models.find_model("qwen3-vl:7b") or models.find_model("qwen2.5vl:7b")
    warning = models.free_ram_warning(model, 8.0)
    assert warning is not None
    assert model.label in warning


def test_enough_headroom_does_not_warn():
    model = models.find_model(DEFAULT_MODEL)
    assert models.free_ram_warning(model, 16.0) is None
    assert models.free_ram_warning(model, None) is None


@pytest.mark.parametrize(
    "name",
    [
        "gemma4:31b-cloud",
        "GEMMA4:31B-CLOUD",
        "gemma4:cloud",
        "gpt-oss:120b-cloud",
        "qwen3-coder:480b-cloud",
    ],
)
def test_cloud_models_are_detected(name):
    assert models.is_cloud_model(name) is True


@pytest.mark.parametrize(
    "name",
    [
        "qwen3-vl:4b-instruct",
        "gemma4:31b",
        "llama3:latest",
        "my-cloud-local:7b",
    ],
)
def test_local_models_are_not_cloud(name):
    assert models.is_cloud_model(name) is False


def test_cloud_catalog_is_sane():
    cloud = models.get_cloud_models()
    assert cloud, "the wizard needs at least one cloud entry"
    names = [model.name for model in cloud]
    assert len(names) == len(set(names))
    for model in cloud:
        assert models.is_cloud_model(model.name)
        assert model.disk_gb == 0.0
        assert model.ram_gb == 0.0
        assert model.label and model.note
