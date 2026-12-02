from __future__ import annotations

import io

import pytest
from PIL import Image

from paiv.capture import RawCapture
from paiv.imaging import ImagingError, prepare_image


def raw_bgra(width: int, height: int, red: int = 10, green: int = 20, blue: int = 30):
    pixel = bytes((blue, green, red, 255))
    return RawCapture(pixel * (width * height), width, height)


def open_image(data: bytes) -> Image.Image:
    return Image.open(io.BytesIO(data))


def test_png_is_downscaled_and_keeps_colour():
    prepared = prepare_image(raw_bgra(4000, 2000), max_long_side=1600)
    assert prepared.mime == "image/png"
    assert (prepared.original_width, prepared.original_height) == (4000, 2000)
    assert max(prepared.width, prepared.height) == 1600
    with open_image(prepared.data) as image:
        assert image.size == (1600, 800)
        assert image.getpixel((0, 0)) == (10, 20, 30)


def test_small_images_are_never_upscaled():
    prepared = prepare_image(raw_bgra(320, 200), max_long_side=1600)
    assert (prepared.width, prepared.height) == (320, 200)


def test_jpeg_output():
    prepared = prepare_image(raw_bgra(100, 80), image_format="jpeg")
    assert prepared.mime == "image/jpeg"
    with open_image(prepared.data) as image:
        assert image.format == "JPEG"
        assert image.size == (100, 80)


def test_encoded_png_input_is_accepted():
    buffer = io.BytesIO()
    Image.new("RGB", (640, 480), (1, 2, 3)).save(buffer, format="PNG")
    raw = RawCapture(buffer.getvalue(), 0, 0, encoded=True)
    prepared = prepare_image(raw, max_long_side=320)
    assert max(prepared.width, prepared.height) == 320
    assert prepared.original_width == 640


def test_incomplete_bgra_is_rejected():
    raw = RawCapture(b"\x00" * 10, 4, 4)
    with pytest.raises(ImagingError, match="incomplete"):
        prepare_image(raw)


def test_invalid_format_is_rejected():
    with pytest.raises(ImagingError, match="Unsupported"):
        prepare_image(raw_bgra(10, 10), image_format="webp")


def test_no_size_is_rejected():
    with pytest.raises(ImagingError, match="no size"):
        prepare_image(RawCapture(b"", 0, 0))
