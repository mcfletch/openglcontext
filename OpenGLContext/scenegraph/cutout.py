"""Pictures that are cut out by their alpha: foliage, fences, impostor cards.

The colour under a transparent pixel is never seen at full size, but linear
filtering and mipmaps average it into the pixels beside it. A picture saved
with black there draws darker the further away it is, by as much as it is
transparent. :func:`bleed_colour` fills those pixels with the colour of the
picture around them, and leaves the alpha as it was.
"""
from __future__ import annotations

import io

import numpy as np
from PIL import Image

__all__ = ['bleed_colour', 'bled_png']


def bleed_colour(image: Image.Image) -> Image.Image:
    """``image`` as RGBA, its transparent pixels coloured from their neighbours.

    Each takes the average of the opaque colour in the smallest block around it
    that holds any. An image with no transparent or no visible pixel is returned
    as it is.
    """
    pixels = np.asarray(image.convert('RGBA'))
    hidden = pixels[..., 3] == 0
    if not hidden.any() or hidden.all():
        return image.convert('RGBA')
    # colour weighted by alpha, halved until one pixel is left; then each hole
    # is filled from the level above, coarsest first
    weight = pixels[..., 3].astype('f4') / 255.0
    levels = [(pixels[..., :3] * weight[..., None], weight)]
    while max(levels[-1][1].shape) > 1:
        colour, weight = levels[-1]
        levels.append((_halved(colour), _halved(weight)))
    colour, weight = levels.pop()
    filled = colour / np.maximum(weight, 1e-12)[..., None]
    for colour, weight in reversed(levels):
        height, width = weight.shape
        above = np.repeat(np.repeat(filled, 2, axis=0), 2, axis=1)[:height, :width]
        seen = weight > 0
        filled = np.where(seen[..., None], colour / np.maximum(weight, 1e-12)[..., None], above)
    result = pixels.copy()
    result[hidden, :3] = np.clip(np.round(filled[hidden]), 0, 255).astype('u1')
    return Image.fromarray(result)


def _halved(values: np.ndarray) -> np.ndarray:
    """``values`` summed over blocks of two by two, an odd edge padded with nothing."""
    pad = [(0, values.shape[0] % 2), (0, values.shape[1] % 2)] + [(0, 0)] * (values.ndim - 2)
    values = np.pad(values, pad)
    height, width = values.shape[0] // 2, values.shape[1] // 2
    summed: np.ndarray = values.reshape((height, 2, width, 2) + values.shape[2:]).sum(axis=(1, 3))
    return summed


def bled_png(data: bytes) -> bytes:
    """The encoded picture ``data`` with its colour bled, encoded as PNG."""
    held = io.BytesIO()
    with Image.open(io.BytesIO(data)) as image:
        bleed_colour(image).save(held, 'PNG')
    return held.getvalue()
