"""Curated vision-model catalog.

Only models measured (or explicitly planned) for paiv are listed, so the
wizard never presents a random list of hundreds of tags to a beginner. Any
model can still be set by hand in ``config.json``.

Sizes are approximate on-disk downloads and are shown before a pull so the
user knows what a choice costs. ``min_ram_gb`` is the total system RAM below
which the model is not offered as the recommended default.

Cloud models are available through a signed-in local Ollama server.
These run in Ollama's cloud and require `ollama signin` first.
"""

from __future__ import annotations

from dataclasses import dataclass

from .config import DEFAULT_MODEL


#: Canonical names for the models paiv knows about.  Keeping these as constants
#: avoids typos and makes it easy to change a tag in one place.
MODEL_QWEN3_VL_4B = "qwen3-vl:4b-instruct"
MODEL_QWEN3_VL_2B = "qwen3-vl:2b-instruct"
MODEL_QWEN2_5_VL_7B = "qwen2.5vl:7b"
MODEL_QWEN3_VL_8B = "qwen3-vl:8b-instruct"

#: Cloud models available through a signed-in local Ollama server.
#: These models run in Ollama's cloud and are accessed through localhost:11434
#: after signing in with `ollama signin`.
MODEL_CLOUD_GEMMA_4_31B = "gemma4:31b-cloud"
MODEL_CLOUD_GEMMA_4_31B_ALT = "gemma4:31b"
MODEL_CLOUD_GPT_OSS_120B = "gpt-oss:120b-cloud"
MODEL_CLOUD_QWEN3_CODER_480B = "qwen3-coder:480b-cloud"


@dataclass(frozen=True)
class VisionModel:
    name: str
    label: str
    disk_gb: float
    ram_gb: float
    min_ram_gb: float
    note: str

    def __str__(self) -> str:
        return f"{self.label} ({self.name})"


MODEL_CATALOG: tuple[VisionModel, ...] = (
    VisionModel(
        name=MODEL_QWEN3_VL_4B,
        label="Qwen3-VL 4B",
        disk_gb=3.3,
        ram_gb=4.5,
        min_ram_gb=12.0,
        note="Recommended: reads forms and UI text well, 4/4 on the test questionnaire.",
    ),
    VisionModel(
        name=MODEL_QWEN3_VL_2B,
        label="Qwen3-VL 2B",
        disk_gb=1.9,
        ram_gb=3.0,
        min_ram_gb=6.0,
        note="About twice as fast, slightly less accurate; best on 8 GB machines.",
    ),
    VisionModel(
        name=MODEL_QWEN2_5_VL_7B,
        label="Qwen2.5-VL 7B",
        disk_gb=6.0,
        ram_gb=7.5,
        min_ram_gb=16.0,
        note="Best at small or dense text; needs a lot of free memory.",
    ),
    VisionModel(
        name=MODEL_QWEN3_VL_8B,
        label="Qwen3-VL 8B",
        disk_gb=6.6,
        ram_gb=9.0,
        min_ram_gb=24.0,
        note="Most accurate and slowest; for 32 GB machines.",
    ),
)

_BY_NAME = {model.name: model for model in MODEL_CATALOG}


def catalog() -> tuple[VisionModel, ...]:
    return MODEL_CATALOG


def normalize_model_name(name: str) -> str:
    """``qwen3-vl:4b-instruct`` and the same name with ``:latest`` compare equal."""
    text = name.strip()
    if not text:
        return text
    last = text.rsplit("/", 1)[-1]
    if ":" not in last:
        return text + ":latest"
    return text


def find_model(name: str) -> VisionModel | None:
    wanted = normalize_model_name(name)
    for model in MODEL_CATALOG:
        if normalize_model_name(model.name) == wanted:
            return model
    return None


def recommend_model(total_ram_gb: float | None) -> VisionModel:
    """Pick a default for the machine's memory (4B unless RAM is unusual)."""
    if total_ram_gb is None:
        return _BY_NAME[DEFAULT_MODEL]
    if total_ram_gb >= 24.0:
        return _BY_NAME[MODEL_QWEN3_VL_8B]
    if total_ram_gb >= 12.0:
        return _BY_NAME[DEFAULT_MODEL]
    if total_ram_gb >= 6.0:
        return _BY_NAME[MODEL_QWEN3_VL_2B]
    return _BY_NAME[MODEL_QWEN3_VL_2B]


def free_ram_warning(model: VisionModel, total_ram_gb: float | None) -> str | None:
    """Warn when a model would leave the machine with less than ~3 GB spare."""
    if total_ram_gb is None:
        return None
    headroom = total_ram_gb - model.ram_gb
    if headroom >= 3.0:
        return None
    return (
        f"{model.label} uses about {model.ram_gb:g} GB at runtime and this computer "
        f"has {total_ram_gb:g} GB, so other apps may have to wait."
    )


def is_cloud_model(name: str) -> bool:
    """Check if a model name refers to a cloud model (runs in Ollama's cloud).

    Cloud models use the ``:cloud`` or ``-cloud`` suffix and are accessed
    through a signed-in local Ollama server at ``127.0.0.1:11434``.
    """
    normalized = normalize_model_name(name).lower()
    # Check for :cloud suffix (e.g., gemma4:31b-cloud) or -cloud suffix
    return normalized.endswith(":cloud") or normalized.endswith("-cloud")


def get_cloud_models() -> tuple[VisionModel, ...]:
    """Return cloud model catalog entries for the wizard."""
    return (
        VisionModel(
            name=MODEL_CLOUD_GEMMA_4_31B,
            label="Gemma 4 31B (cloud)",
            disk_gb=0.0,
            ram_gb=0.0,
            min_ram_gb=0.0,
            note="Runs in Ollama's cloud; requires `ollama signin` first.",
        ),
        VisionModel(
            name=MODEL_CLOUD_GPT_OSS_120B,
            label="GPT-OSS 120B (cloud)",
            disk_gb=0.0,
            ram_gb=0.0,
            min_ram_gb=0.0,
            note="Runs in Ollama's cloud; requires `ollama signin` first.",
        ),
        VisionModel(
            name=MODEL_CLOUD_QWEN3_CODER_480B,
            label="Qwen3-Coder 480B (cloud)",
            disk_gb=0.0,
            ram_gb=0.0,
            min_ram_gb=0.0,
            note="Runs in Ollama's cloud; requires `ollama signin` first.",
        ),
    )