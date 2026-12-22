"""The fog grid's integration along one column of the view, in NumPy, against the closed form of a slab of air.

The engine's grid has 64 slices between 0.5 m and 160 m, each a cell with an extinction ``sigma`` (1/m) and a source ``S`` (the light the
cell scatters toward the eye per metre).  ``fog_integrate.slang`` walks a column from the eye and, for each slice, adds the light the slice
scatters, attenuated by the slices in front of it, and multiplies the transmittance by what the slice lets through.  Inside a slice it
solves the equation for a constant ``sigma`` and ``S`` exactly, which :func:`integrate_column` repeats.  :func:`integrate_rectangles` is the
sum a reader would write first: the slice's source times its thickness, with no attenuation inside the slice.

Three things are computed.  A homogeneous slab, where the grid's scheme equals the closed form for any number of slices and the rectangle
sum does not.  A medium that thins with height, where both schemes approach a fine quadrature as slices are added.  The temporal blend of
a cell whose value changes across it, which a jittered sample and a weight of 0.1 turn into the cell's average.

Run it with ``python docs/guide/examples/media_froxels.py``.
"""
from __future__ import annotations

import math
from typing import Callable

import numpy as np

NEAR = 0.5
RANGE = 160.0
SLICES = 64
#: The share a frame's cells weigh against the history (``HISTORY_WEIGHT`` of ``passes/fogvolume.py``).
HISTORY_WEIGHT = 0.1
#: Below this extinction (1/m) a slice's light is its source times its thickness, as in the shader.
LEAST_EXTINCTION = 1e-7


def slice_depths(slices: int = SLICES, near: float = NEAR, far: float = RANGE) -> np.ndarray:
    """The ``slices + 1`` depths along the view axis, in metres, at which the slices of an exponentially spaced grid begin and end."""
    return near * np.exp(math.log(far / near) * np.arange(slices + 1) / slices)


def integrate_column(extinction: np.ndarray, source: np.ndarray, depths: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The light scattered toward the eye and the transmittance at the end of each slice, for a column of cells.

    ``extinction`` (1/m) and ``source`` (light per metre) hold one value for each slice and ``depths`` the slice boundaries in metres along the
    ray.  A slice of thickness ``t`` leaves ``kept = exp(-sigma t)`` of the light behind it and adds ``S (1 - kept) / sigma`` of its own,
    which is ``S t`` where ``sigma`` is under :data:`LEAST_EXTINCTION`.  This is the loop of ``integrate_columns`` in ``fog_integrate.slang``.
    """
    light = np.zeros(len(extinction))
    transmittance = np.ones(len(extinction))
    total, through = 0.0, 1.0
    for k, (sigma, scattered) in enumerate(zip(extinction, source)):
        thickness = depths[k + 1] - depths[k]
        kept = math.exp(-sigma * thickness)
        added = scattered * (1.0 - kept) / sigma if sigma > LEAST_EXTINCTION else scattered * thickness
        total += through * added
        through *= kept
        light[k], transmittance[k] = total, through
    return light, transmittance


def integrate_rectangles(extinction: np.ndarray, source: np.ndarray, depths: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The same column with the source of each slice taken as ``S t`` and attenuated only by the slices in front of it."""
    light = np.zeros(len(extinction))
    transmittance = np.ones(len(extinction))
    total, through = 0.0, 1.0
    for k, (sigma, scattered) in enumerate(zip(extinction, source)):
        thickness = depths[k + 1] - depths[k]
        total += through * scattered * thickness
        through *= math.exp(-sigma * thickness)
        light[k], transmittance[k] = total, through
    return light, transmittance


def slab(extinction: float, radiance: float, distance: float) -> tuple[float, float]:
    """The light and the transmittance of a homogeneous medium of ``extinction`` (1/m) lit by ``radiance`` over ``distance`` metres.

    The source is ``sigma * radiance``, so the light is ``radiance (1 - exp(-sigma d))`` and the transmittance ``exp(-sigma d)``.
    """
    kept = math.exp(-extinction * distance)
    return radiance * (1.0 - kept), kept


def homogeneous_errors(extinction: float = 0.05, radiance: float = 1.0, slices: tuple[int, ...] = (4, 8, 16, 64)) -> dict[int, tuple[float, float]]:
    """For each slice count the error of the grid's scheme and of the rectangle sum in the light at 160 m, against :func:`slab` over the 159.5 m the grid covers."""
    errors = {}
    for count in slices:
        depths = slice_depths(count)
        sigma = np.full(count, extinction)
        source = sigma * radiance
        truth, _kept = slab(extinction, radiance, depths[-1] - depths[0])
        exact = integrate_column(sigma, source, depths)[0][-1]
        rectangles = integrate_rectangles(sigma, source, depths)[0][-1]
        errors[count] = (abs(exact - truth), abs(rectangles - truth))
    return errors


def height_fog(extinction: float = 0.06, falloff: float = 0.05, slope: float = 0.2) -> Callable[[np.ndarray], np.ndarray]:
    """The extinction at distances along a ray that climbs ``slope`` metres for each metre, in a medium that falls as ``exp(-falloff h)`` from the ground."""
    return lambda distance: extinction * np.exp(-falloff * slope * distance)


def thinning_errors(slices: tuple[int, ...] = (8, 16, 32, 64, 128), radiance: float = 1.0) -> dict[int, tuple[float, float]]:
    """For each slice count the error of the grid's scheme and of the rectangle sum, in a medium that thins with height.

    The reference is the grid's scheme over 20,000 slices of equal thickness, which is a fine quadrature of the integral.  A cell holds the
    extinction at the middle of its slice in slice index, which is the average over a sequence of jitters.
    """
    sigma_at = height_fog()
    edges = np.linspace(NEAR, RANGE, 20001)
    middles = 0.5 * (edges[1:] + edges[:-1])
    reference = integrate_column(sigma_at(middles), sigma_at(middles) * radiance, edges)[0][-1]
    errors = {}
    for count in slices:
        depths = slice_depths(count)
        centres = NEAR * np.exp(math.log(RANGE / NEAR) * (np.arange(count) + 0.5) / count)
        cell = sigma_at(centres)
        exact = integrate_column(cell, cell * radiance, depths)[0][-1]
        rectangles = integrate_rectangles(cell, cell * radiance, depths)[0][-1]
        errors[count] = (abs(exact - reference), abs(rectangles - reference))
    return errors


def halton(index: int, base: int) -> float:
    """The ``index``-th number of the Halton sequence of ``base``, in 0 to 1 (``jitter`` of ``passes/fogvolume.py``)."""
    result, fraction = 0.0, 1.0
    while index > 0:
        fraction /= base
        result += fraction * (index % base)
        index //= base
    return result


def blended_cell(frames: int = 64, weight: float = HISTORY_WEIGHT, edge: float = 0.3, jittered: bool = True) -> np.ndarray:
    """The value of a cell over ``frames`` frames, the history blended toward each frame's sample by ``weight``.

    The cell holds light that is 1 across the first ``edge`` of it and 0 over the rest (a shaft's edge), so its average is ``edge``.  A frame
    samples one point of the cell: the middle where ``jittered`` is false, the Halton sequence of base 2 repeating every 16 frames where it
    is true.  The first frame takes the sample whole.
    """
    value = np.zeros(frames)
    held = 0.0
    for frame in range(frames):
        at = halton(frame % 16 + 1, 2) if jittered else 0.5
        sample = 1.0 if at < edge else 0.0
        held = sample if frame == 0 else held + weight * (sample - held)
        value[frame] = held
    return value


def settled_error(frames: int = 64, edge: float = 0.3, jittered: bool = True) -> float:
    """The greatest distance of the blended cell from the cell's average, ``edge``, over the last 16 frames."""
    return float(np.abs(blended_cell(frames, edge=edge, jittered=jittered)[-16:] - edge).max())


def main() -> None:
    """Print the three comparisons the page quotes."""
    depths = slice_depths()
    thickness = np.diff(depths)
    print('%d slices from %.1f m to %.1f m: each is %.1f%% as thick as the depth it starts at' % (SLICES, depths[0], depths[-1], 100.0 * (thickness / depths[:-1]).mean()))
    print('homogeneous slab, sigma 0.05, light at 160 m (truth %.5f), error of the grid scheme and of the rectangle sum:' % slab(0.05, 1.0, RANGE)[0])
    for count, (exact, rectangles) in homogeneous_errors().items():
        print('  %3d slices: %.2e  %.2e' % (count, exact, rectangles))
    print('medium that thins with height, error against a fine quadrature:')
    for count, (exact, rectangles) in thinning_errors().items():
        print('  %3d slices: %.2e  %.2e' % (count, exact, rectangles))
    print('cell with a shaft edge across it, average 0.3, greatest error over the last 16 of 64 frames:')
    print('  sample at the middle: %.2f   jittered: %.2f' % (settled_error(jittered=False), settled_error(jittered=True)))


if __name__ == '__main__':
    main()
