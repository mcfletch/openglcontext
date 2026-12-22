"""The sampled-shadow filter of ``shaders/slang/rt_shadow_filter.slang`` in NumPy, on a noisy shadow image.

Each pixel of the image is the share of a light that reaches a surface, estimated by one ray: 1 where the ray met nothing and 0
where it met something.  Where the light has an area, a pixel in the penumbra is 0 or 1 by chance, so the image is noise there.  The filter
is four steps of a 3 by 3 kernel whose taps lie 1, 2, 4 and 8 pixels apart (an a-trous, "with holes", filter).  A tap counts for less the
farther its surface point is from the pixel's plane, the less its normal agrees, and the farther its value is from the pixel's against the
spread two estimates of one value can have by chance.

The scene is two planes seen from the front: a floor (top 36 rows of the picture) and a wall that meets it, which is tilted away.  A
penumbra runs down the floor, a hard shadow edge crosses the wall.

Run it with ``python docs/guide/examples/lighting_filter.py``.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

STEPS = (1, 2, 4, 8)
SIZE = 64
SPLIT = 36


@dataclass
class Picture:
    """What the filter reads: the estimated share of light, the surface normals and positions, and the chance spread of each pixel."""

    share: np.ndarray
    truth: np.ndarray
    normal: np.ndarray
    position: np.ndarray
    spread: np.ndarray


def make_picture(seed: int = 7, size: int = SIZE, split: int = SPLIT) -> Picture:
    """The two planes, the true share of light of each pixel, and one ray's estimate of it.

    The floor's true share rises from 0 to 1 across a penumbra 24 pixels wide, so a ray there is 1 with that probability, and its
    spread is 0.5.  The wall has a hard edge, 0.25 to the left and 1 to the right, that every ray agrees on, so its spread is 0.
    """
    rng = np.random.default_rng(seed)
    rows, columns = np.mgrid[0:size, 0:size].astype(np.float64)
    truth = np.zeros((size, size))
    spread = np.zeros((size, size))
    floor = rows < split
    truth[floor] = np.clip((columns[floor] - (size / 2 - 12)) / 24.0, 0.0, 1.0)
    spread[floor] = 0.5
    truth[~floor] = np.where(columns[~floor] < size / 2, 0.25, 1.0)
    share = np.where(floor, (rng.random((size, size)) < truth).astype(np.float64), truth)
    normal = np.zeros((size, size, 3))
    normal[floor] = (0.0, 0.0, 1.0)
    tilt = np.deg2rad(60.0)
    normal[~floor] = (0.0, np.sin(tilt), np.cos(tilt))
    depth = np.where(floor, 5.0, 5.0 + 0.05 * (rows - split))
    position = np.stack([(columns - size / 2) * 0.05, -(rows - size / 2) * 0.05, -depth], axis=-1)
    return Picture(share, truth, normal, position, spread)


def atrous_step(picture: Picture, share: np.ndarray, step: int, edge_stopping: bool = True) -> np.ndarray:
    """One step of the filter over ``share``: each pixel is the weighted mean of the 3 by 3 taps ``step`` pixels apart about it.

    The weight of a tap is the kernel (1 2 1 along each axis), times ``exp(-d / (0.01 z + 0.01))`` for its distance ``d`` from the
    pixel's plane at eye distance ``z``, times the cosine between the normals to the 32nd power, times ``exp(-difference / chance)``
    where ``chance = 3 spread + 0.01``, and 1e-6.  The edge of the picture repeats its last pixel.  With ``edge_stopping`` false the weight is
    the kernel alone.
    """
    size = share.shape[0]
    out = np.zeros_like(share)
    total = np.zeros_like(share)
    rows, columns = np.mgrid[0:size, 0:size]
    distance = -picture.position[..., 2]
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            at_y = np.clip(rows + dy * step, 0, size - 1)
            at_x = np.clip(columns + dx * step, 0, size - 1)
            kernel = float((2 - abs(dx)) * (2 - abs(dy)))
            off_plane = np.abs(np.einsum('...i,...i', picture.position[at_y, at_x] - picture.position, picture.normal))
            agree = np.maximum(np.einsum('...i,...i', picture.normal, picture.normal[at_y, at_x]), 0.0)
            chance = 3.0 * np.maximum(picture.spread, picture.spread[at_y, at_x]) + 0.01
            differs = np.abs(share[at_y, at_x] - share)
            if not edge_stopping:
                out += kernel * share[at_y, at_x]
                total += kernel
                continue
            weight = kernel * np.exp(-off_plane / (0.01 * distance + 0.01)) * agree ** 32 * np.exp(-differs / chance) + 1e-6
            out += weight * share[at_y, at_x]
            total += weight
    return np.asarray(out / total)


def filtered(picture: Picture, steps: tuple[int, ...] = STEPS, edge_stopping: bool = True) -> np.ndarray:
    """The image after each of ``steps`` in turn, each step reading the image the one before made."""
    share = picture.share
    for step in steps:
        share = atrous_step(picture, share, step, edge_stopping)
    return share


def reach(steps: tuple[int, ...] = STEPS) -> int:
    """How many pixels either side of a pixel the steps' taps reach: the sum of the steps."""
    return sum(steps)


def error(image: np.ndarray, truth: np.ndarray, region: np.ndarray) -> float:
    """The root mean square difference of ``image`` from ``truth`` over the pixels of ``region``."""
    return float(np.sqrt(np.mean((image[region] - truth[region]) ** 2)))


def main() -> None:
    picture = make_picture()
    result = filtered(picture)
    floor = np.zeros(picture.share.shape, bool)
    floor[:SPLIT - 2] = True
    wall = np.zeros_like(floor)
    wall[SPLIT + 2:] = True
    print('taps of the four steps reach %d pixels either side of a pixel' % reach())
    print('floor penumbra: rms error from the true share %.3f before, %.3f after' % (error(picture.share, picture.truth, floor), error(result, picture.truth, floor)))
    left, right = SIZE // 2 - 1, SIZE // 2
    row = SPLIT + 12
    print('wall edge, columns %d and %d of row %d: %.3f and %.3f before, %.3f and %.3f after' % (
        left, right, row, picture.share[row, left], picture.share[row, right], result[row, left], result[row, right]))
    plain = filtered(picture, edge_stopping=False)
    print('the same steps with the kernel alone: the wall edge reads %.3f and %.3f' % (plain[row, left], plain[row, right]))
    print('floor row %d next to the wall row %d, column 40: %.3f and %.3f after' % (SPLIT - 1, SPLIT, result[SPLIT - 1, 40], result[SPLIT, 40]))


if __name__ == '__main__':
    main()
