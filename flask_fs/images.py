"""
This module handle image operations (thumbnailing, resizing...)
"""

import logging
from io import BytesIO

from PIL import Image

log = logging.getLogger(__name__)


def make_thumbnail(file, size, bbox=None):
    """
    Generate a thumbnail for a given image file.

    :param file file: The source image file to thumbnail
    :param int size: The thumbnail size in pixels (Thumbnails are squares)
    :param tuple bbox: An optionnal Bounding box definition for the thumbnail
    :returns: A `BytesIO` with the thumbnail image
    """
    image = Image.open(file)
    if bbox:
        thumbnail = crop_thumbnail(image, size, bbox)
    else:
        thumbnail = center_thumbnail(image, size)
    return _img_to_file(thumbnail)


def center_thumbnail(image, size):
    """
    Resize the image to fit in a square of `size` pixels, centered on a
    transparent background.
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
    Crop the image to `bbox`, then resize it to a square of `size` pixels.
    """
    return image.crop(bbox).resize((size, size), Image.LANCZOS)


def resize(file, size):
    """
    Shrink the image to fit in a square of `size` pixels, if it is bigger.
    Always return a `BytesIO`, also when the image is not resized.
    """
    image = Image.open(file)
    if image.size[0] > size or image.size[1] > size:
        ratio = min(size / image.size[0], size / image.size[1])
        size = (image.size[0] * ratio, image.size[1] * ratio)

        image.thumbnail(size, Image.LANCZOS)

    return _img_to_file(image)


def optimize(file):
    """
    Save the image again with the Pillow `optimize` option.
    Return a `BytesIO`.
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
