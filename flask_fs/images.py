"""
This module contains the image operations: thumbnail, resize and
optimization.
"""

import logging
from io import BytesIO

from PIL import Image

log = logging.getLogger(__name__)


def make_thumbnail(file, size, bbox=None):
    """
    Return a square thumbnail of the given image file.

    If the caller gives `bbox`, crop the image to this box. If not, put
    the full image in the center of a transparent background.

    :param file file: The image file.
    :param int size: The size of each side of the thumbnail, in pixels.
    :param tuple bbox: An optional bounding box to crop, as
        (left, upper, right, lower).
    :returns: A `BytesIO` that contains the thumbnail.
    """
    image = Image.open(file)
    if bbox:
        thumbnail = crop_thumbnail(image, size, bbox)
    else:
        thumbnail = center_thumbnail(image, size)
    return _img_to_file(thumbnail)


def center_thumbnail(image, size):
    """
    Return a square image of `size` pixels with the given image in its
    center, on a transparent background. The image keeps its proportions.
    """
    result = Image.new("RGBA", (size, size), (255, 255, 255, 0))
    if image.size[0] > image.size[1]:
        new_size = (size, int(image.size[1] * size / image.size[0]))
    else:
        new_size = (int(image.size[0] * size / image.size[1]), size)

    resized = image.resize(new_size, Image.LANCZOS)
    position = (int((size - new_size[0]) / 2), int((size - new_size[1]) / 2))
    result.paste(resized, position)
    return result


def crop_thumbnail(image, size, bbox):
    """
    Crop the given image to `bbox`, then resize the result to a square of
    `size` pixels. The image can lose its proportions.
    """
    return image.crop(bbox).resize((size, size), Image.LANCZOS)


def resize(file, size):
    """
    Return the given image file as a `BytesIO`. If a side of the image is
    larger than `size` pixels, make the image smaller first. The image
    keeps its proportions.
    """
    image = Image.open(file)
    if image.size[0] > size or image.size[1] > size:
        ratio = min(size / image.size[0], size / image.size[1])
        size = (image.size[0] * ratio, image.size[1] * ratio)

        image.thumbnail(size, Image.LANCZOS)

    return _img_to_file(image)


def optimize(file):
    """
    Save the given image file again with the `optimize` option of Pillow.
    Return the result as a `BytesIO`.
    """
    image = Image.open(file)
    return _img_to_file(image)


def _img_to_file(image):
    out = BytesIO()
    if image.mode == "CMYK":
        image = image.convert("RGBA")
    image.save(out, image.format or "png", optimize=True)
    out.seek(0)
    return out
