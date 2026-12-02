"""Resize and encode a screenshot for the vision model.

The long side is capped (1600 px by default) and images are never upscaled:
Qwen3-VL tokenizes a 1440 px and a 960 px screenshot to roughly the same
number of image tokens, so the cap is about memory and socket bytes, not speed.
"""

from __future__ import annotations

import io
from dataclasses import dataclass

from PIL import Image

from .capture import RawCapture

MAX_ENCODED_BYTES = 8 * 1024 * 1024


class ImagingError(RuntimeError):
    """A screenshot could not be decoded, resized or encoded."""


@dataclass(frozen=True)
class PreparedImage:
    data: bytes
    mime: str
    width: int
    height: int
    original_width: int
    original_height: int

    @property
    def kilobytes(self) -> int:
        return round(len(self.data) / 1024)


def prepare_image(
    raw: RawCapture,
    max_long_side: int = 1600,
    image_format: str = "png",
) -> PreparedImage:
    """Convert, downscale and encode one capture. Bytes stay in memory."""
    if image_format not in {"png", "jpeg"}:
        raise ImagingError(f"Unsupported image format {image_format!r}.")
    if not isinstance(max_long_side, int) or max_long_side < 1:
        raise ImagingError("The screenshot size limit must be a positive number.")

    image = _open(raw)
    try:
        original_width, original_height = image.size
        image = _downscale(image, max_long_side)
        data, mime = _encode(image, image_format)
        if len(data) > MAX_ENCODED_BYTES and mime == "image/png":
            # A photograph-like screen can exceed the cap as PNG; JPEG is an
            # acceptable fallback because Ollama decodes both.
            data, mime = _encode(image, "jpeg")
        if len(data) > MAX_ENCODED_BYTES:
            raise ImagingError(
                "The screenshot is too large to send, even after resizing it. "
                "Try a lower capture.max_long_side in the settings."
            )
        return PreparedImage(
            data=data,
            mime=mime,
            width=image.width,
            height=image.height,
            original_width=original_width,
            original_height=original_height,
        )
    finally:
        image.close()


def _open(raw: RawCapture) -> Image.Image:
    try:
        if raw.encoded:
            with Image.open(io.BytesIO(raw.data)) as opened:
                opened.load()
                return opened.convert("RGB")
        if raw.width <= 0 or raw.height <= 0:
            raise ImagingError("The screenshot has no size.")
        expected = raw.width * raw.height * 4
        if len(raw.data) != expected:
            raise ImagingError("The screenshot data is incomplete.")
        # mss returns BGRA in byte order B, G, R, A.
        return Image.frombytes("RGB", (raw.width, raw.height), raw.data, "raw", "BGRX")
    except ImagingError:
        raise
    except Exception as exc:
        raise ImagingError(
            f"The screenshot could not be read ({type(exc).__name__})."
        ) from None


def _downscale(image: Image.Image, max_long_side: int) -> Image.Image:
    width, height = image.size
    longest = max(width, height)
    if longest <= max_long_side:
        return image
    scale = max_long_side / longest
    size = (max(1, round(width * scale)), max(1, round(height * scale)))
    resized = image.resize(size, Image.Resampling.LANCZOS)
    image.close()
    return resized


def _encode(image: Image.Image, image_format: str) -> tuple[bytes, str]:
    buffer = io.BytesIO()
    if image_format == "jpeg":
        image.save(buffer, format="JPEG", quality=88, optimize=True)
        return buffer.getvalue(), "image/jpeg"
    image.save(buffer, format="PNG", compress_level=6)
    return buffer.getvalue(), "image/png"
