"""One ray a pixel on a flat patch of light, filtered by the first two draws of the traced bounce light's filter and accumulated over frames.

A surface whose light is a fixed share ``light`` of a wall of radiance 1 gives each traced pixel one sample: 1 where the ray finds the wall and 0
where it leaves (the estimate of ``gi_bounce_estimate``). The pixels are traced in a checkerboard that swaps each frame, as ``trace_fragment``
of ``rt_gi.slang`` does. ``rt_gi_resolve.slang`` weighs the 5 x 5 pixels about a pixel by their distance (a surface of one plane has no depth or
normal weights to apply), first with the neighbours 1 pixel apart and then 3 pixels apart, and ``RayFilter`` blends the second draw's result with
the frames before it with the weight :func:`~OpenGLContext.passes.device.rayfilter.frame_weight` gives a still view. A flat patch has no edges, so the weights of depth and normal are 1.
The third draw, ``STRIDES[2]`` apart, takes neighbours only for a pixel of few frames, and is left out here.

Run it with ``python docs/guide/examples/gi_filter.py``.
"""
from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

from OpenGLContext.passes.device.raybounce import STRIDES
from OpenGLContext.passes.device.rayfilter import SETTLE, frame_weight

__all__ = ['REACH', 'spatial_weights', 'traced_mask', 'ray_samples', 'filter_pass', 'filtered_frame', 'noise_by_stage', 'main']

#: The neighbours taken each way from a pixel (``REACH`` of ``rt_gi_resolve.slang``).
REACH = 2

Array = NDArray[np.float64]


def spatial_weights() -> Array:
    """The 5 x 5 weights ``exp(-(dx^2 + dy^2) / 3)`` of the neighbours of a pixel."""
    offsets = np.arange(-REACH, REACH + 1)
    dx, dy = np.meshgrid(offsets, offsets)
    return np.exp(-(dx * dx + dy * dy) / 3.0)


def traced_mask(shape: tuple[int, int], frame: int) -> NDArray[np.bool_]:
    """The pixels traced in ``frame``: the checkerboard that swaps each frame."""
    y, x = np.indices(shape)
    mask: NDArray[np.bool_] = ((x + y + frame) & 1) == 0
    return mask


def ray_samples(shape: tuple[int, int], light: float, rng: np.random.Generator, frame: int) -> tuple[Array, NDArray[np.bool_]]:
    """One sample for each traced pixel of ``frame``, and the mask of the pixels that have one."""
    mask = traced_mask(shape, frame)
    return (rng.random(shape) < light).astype(np.float64) * mask, mask


def filter_pass(values: Array, valid: NDArray[np.bool_], stride: int) -> tuple[Array, NDArray[np.bool_]]:
    """One draw of the filter: each pixel takes the weighted mean of the valid pixels of its 5 x 5 neighbours ``stride`` pixels apart.

    A pixel none of whose neighbours is valid is left invalid. Taps outside the image read the nearest edge pixel, as the shader's clamp does.
    """
    weights = spatial_weights()
    height, width = values.shape
    padded = REACH * stride
    values_p = np.pad(values * valid, padded, mode='edge')
    valid_p = np.pad(valid, padded, mode='edge')
    total = np.zeros(values.shape)
    summed = np.zeros(values.shape)
    for row in range(2 * REACH + 1):
        for column in range(2 * REACH + 1):
            y0, x0 = row * stride, column * stride
            seen = valid_p[y0:y0 + height, x0:x0 + width]
            weight = weights[row, column] * seen
            total += weight
            summed += weight * values_p[y0:y0 + height, x0:x0 + width]
    found = total > 1e-5
    return np.where(found, summed / np.where(found, total, 1.0), 0.0), found


def filtered_frame(values: Array, valid: NDArray[np.bool_]) -> tuple[Array, Array]:
    """The first two draws of the filter over one frame's samples: the result of the first, and of the second."""
    first, first_valid = filter_pass(values, valid, STRIDES[0])
    second, _found = filter_pass(first, first_valid, STRIDES[1])
    return first, second


def noise_by_stage(light: float = 0.19, size: int = 96, frames: int = SETTLE + 1, seed: int = 4) -> dict[str, float]:
    """The standard deviation of a flat patch of light at each stage: the traced samples, the first draw, the second, and the accumulated frames.

    The mean of every stage is also given (``mean-...``): the filter and the accumulation remove grain and add no bias. Only pixels at least 8
    from the edge are measured.
    """
    rng = np.random.default_rng(seed)
    inner = (slice(8, size - 8),) * 2
    held = np.zeros((size, size))
    stages: dict[str, Array] = {}
    for frame in range(frames):
        values, valid = ray_samples((size, size), light, rng, frame)
        first, second = filtered_frame(values, valid)
        weight = frame_weight(frame, frame)
        held = second if frame == 0 else (1.0 - weight) * held + weight * second
        if frame == 0:
            stages = {'traced': values[valid], 'first draw': first[inner], 'second draw': second[inner]}
    stages['accumulated'] = held[inner]
    found: dict[str, float] = {}
    for name, sample in stages.items():
        found[name] = float(sample.std())
        found['mean-' + name] = float(sample.mean())
    return found


def main() -> None:
    """Print the grain of a flat patch of light after each stage."""
    found = noise_by_stage()
    print('%-14s %8s %8s' % ('stage', 'std', 'mean'))
    for name in ('traced', 'first draw', 'second draw', 'accumulated'):
        print('%-14s %8.4f %8.4f' % (name, found[name], found['mean-' + name]))
    weights = spatial_weights()
    print('effective samples of the 5 x 5 weights: %.1f of 25 taps' % (weights.sum() ** 2 / (weights ** 2).sum()))


if __name__ == '__main__':
    main()
