"""The visibility integral of ambient occlusion on a known configuration: a floor point beside a wall, by horizon slices and by rays.

``arc`` is the closed form ``gtao.slang`` integrates a slice with (Jimenez et al. 2016).  :func:`slice_visibility_of_wall` sums it over the
slices through a point looking straight at a floor, with the horizon of each slice worked out from the wall's geometry in place of a
search of the depth buffer.  :func:`ray_visibility_of_wall` traces cosine-distributed rays at the same wall, as ``rtao.slang`` does, and
:func:`ray_spread` gives the grain of a few rays.  The two visibilities are the same integral by different quadratures.

Run it: ``python docs/guide/examples/reflections_gtao.py``.
"""
from __future__ import annotations

import math

import numpy as np

__all__ = ['arc', 'arc_numeric', 'exact_visibility_of_wall', 'main', 'ray_spread', 'ray_visibility_of_wall', 'slice_visibility_of_wall']


def arc(horizon: float, tilt: float) -> float:
    """The cosine-weighted visible arc of a slice from the view direction out to ``horizon`` (radians, either sign), for a normal ``tilt`` radians from the view.

    This is ``(cos(tilt) + 2 horizon sin(tilt) - cos(2 horizon - tilt)) / 4``, the integral of ``cos(theta - tilt) |sin(theta)|`` from 0 to ``horizon``.
    """
    return 0.25 * (math.cos(tilt) + 2.0 * horizon * math.sin(tilt) - math.cos(2.0 * horizon - tilt))


def arc_numeric(horizon: float, tilt: float, steps: int = 20000) -> float:
    """The integral :func:`arc` is the closed form of, by the midpoint rule over ``steps`` steps."""
    low, high = min(0.0, horizon), max(0.0, horizon)
    step = (high - low) / steps
    theta = low + (np.arange(steps) + 0.5) * step
    return float((np.cos(theta - tilt) * np.abs(np.sin(theta))).sum() * step)


def exact_visibility_of_wall(ratio: float) -> float:
    """The visibility of the wall's point in closed form: ``(1 + 1 / sqrt(1 + ratio^2)) / 2``, since the wall hides a cosine-weighted half-space cut at its top."""
    return 0.5 * (1.0 + 1.0 / math.sqrt(1.0 + ratio * ratio))


def slice_visibility_of_wall(ratio: float, slices: int = 2048) -> float:
    """The visibility of a floor point whose view is its normal, beside an infinite wall of ``ratio`` = height / distance, from ``slices`` slices.

    A slice at azimuth ``phi`` has the wall on the side where ``cos(phi)`` is positive, at an elevation of ``atan(ratio cos(phi))``, which is a horizon
    ``pi / 2`` less from the normal.  The other side of the slice is open to the floor's plane, ``pi / 2``.
    """
    total = 0.0
    for index in range(slices):
        phi = (index + 0.5) * (math.pi / slices)
        near = 0.5 * math.pi - math.atan(ratio * math.cos(phi)) if math.cos(phi) > 0.0 else 0.5 * math.pi
        far = 0.5 * math.pi - math.atan(ratio * math.cos(phi + math.pi)) if math.cos(phi + math.pi) > 0.0 else 0.5 * math.pi
        total += arc(near, 0.0) + arc(-far, 0.0)
    return total / slices


def _cosine_directions(count: int, rng: np.random.Generator) -> np.ndarray:
    """``count`` directions over the hemisphere about +z, with a density proportional to the cosine of the polar angle."""
    u = rng.random((count, 2))
    across = np.sqrt(u[:, 0])
    turn = 2.0 * math.pi * u[:, 1]
    return np.stack([across * np.cos(turn), across * np.sin(turn), np.sqrt(np.maximum(1.0 - u[:, 0], 0.0))], axis=1)


def _hits_wall(directions: np.ndarray, ratio: float) -> np.ndarray:
    """Whether each direction meets the wall at x = 1 below its top, at height ``ratio``."""
    with np.errstate(divide='ignore', invalid='ignore'):
        return (directions[:, 0] > 0.0) & (directions[:, 2] < ratio * directions[:, 0])


def ray_visibility_of_wall(ratio: float, count: int = 1_000_000, seed: int = 2) -> float:
    """The share of ``count`` cosine-distributed rays from the floor point that meet no part of the wall: the mean of ``rtao.slang``'s samples."""
    directions = _cosine_directions(count, np.random.default_rng(seed))
    return float(1.0 - _hits_wall(directions, ratio).mean())


def ray_spread(ratio: float, rays: int, trials: int = 20000, seed: int = 3) -> float:
    """The standard deviation of the visibility estimated from ``rays`` rays, over ``trials`` estimates."""
    directions = _cosine_directions(trials * rays, np.random.default_rng(seed))
    visible = 1.0 - _hits_wall(directions, ratio).reshape(trials, rays).mean(axis=1)
    return float(visible.std())


def main() -> None:
    """Print the visibility beside walls of height 0.5, 1 and 4 times their distance, by slices and by rays, and the grain of 1, 4 and 49 rays."""
    print('wall height / distance   exact   slices   rays')
    for ratio in (0.5, 1.0, 4.0, 1000.0):
        print('%22.1f   %6.4f   %6.4f   %6.4f' % (ratio, exact_visibility_of_wall(ratio), slice_visibility_of_wall(ratio), ray_visibility_of_wall(ratio)))
    for rays in (1, 4, 49):
        print('standard deviation of %2d rays, wall of 1.0: %.3f' % (rays, ray_spread(1.0, rays)))


if __name__ == '__main__':
    main()
