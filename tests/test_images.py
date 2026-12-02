import io

import pytest
from PIL import Image

from flask_fs import images


def image_file(size, mode="RGB", format="PNG"):
    out = io.BytesIO()
    Image.new(mode, size).save(out, format)
    out.seek(0)
    return out


@pytest.mark.parametrize("size", [(100, 50), (50, 100), (60, 60)])
def test_thumbnail_is_a_square_with_the_full_image(size):
    thumbnail = Image.open(images.make_thumbnail(image_file(size), 20))

    assert thumbnail.size == (20, 20)
    # The image keeps its proportions: the rest is transparent.
    left, upper, right, lower = thumbnail.getchannel("A").getbbox()
    assert (right - left, lower - upper) == (
        20 * size[0] // max(size),
        20 * size[1] // max(size),
    )


def test_thumbnail_of_a_bounding_box():
    out = io.BytesIO()
    image = Image.new("RGB", (100, 50), "white")
    image.paste("red", (0, 0, 10, 10))
    image.save(out, "PNG")
    out.seek(0)

    thumbnail = Image.open(images.make_thumbnail(out, 20, (0, 0, 10, 10)))

    assert thumbnail.size == (20, 20)
    assert thumbnail.convert("RGB").getpixel((19, 19)) == (255, 0, 0)


def test_resize_makes_a_large_image_smaller():
    resized = Image.open(images.resize(image_file((100, 50)), 40))

    assert resized.size == (40, 20)


def test_resize_keeps_a_small_image():
    resized = Image.open(images.resize(image_file((100, 50)), 200))

    assert resized.size == (100, 50)


def test_optimize_keeps_the_size_and_the_format():
    optimized = Image.open(
        images.optimize(image_file((100, 50), format="JPEG"))
    )

    assert optimized.size == (100, 50)
    assert optimized.format == "JPEG"


def test_cmyk_image_becomes_a_png():
    optimized = Image.open(
        images.optimize(image_file((10, 10), mode="CMYK", format="JPEG"))
    )

    assert optimized.format == "PNG"
    assert optimized.mode == "RGBA"
