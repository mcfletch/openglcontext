"""A Monte Carlo estimate of the diffuse bounce light a floor point receives from a lit wall, compared with the analytic form factor.

The floor point sits at the origin with its normal along +z. A wall of constant outgoing radiance stands in the plane ``x = distance``,
``width`` metres across (centred on y = 0) and ``height`` metres up from the floor. Directions are drawn over the cosine-weighted
hemisphere, as ``rt_gi.slang`` draws them, so each ray weighs the same and the mean of the rays is the mean radiance the point
receives. Rays that miss the wall leave the scene and bring nothing. That mean is ``wall radiance * F``, with ``F`` the form factor
from the point to the wall.

Run it with ``python docs/guide/examples/gi_bounce_estimate.py``.
"""
from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

__all__ = ['cosine_directions', 'form_factor', 'hits_wall', 'estimates', 'spread', 'main']

#: The wall of the printed table: 1 m away, 2 m across and 2 m high.
DISTANCE, WIDTH, HEIGHT = 1.0, 2.0, 2.0

Array = NDArray[np.float64]


def cosine_directions(count: int, rng: np.random.Generator) -> Array:
    """``count`` unit vectors over the hemisphere about +z with density cos(theta) / pi.

    A point of the unit square ``(u1, u2)`` maps to a radius ``sqrt(u1)`` and an angle ``2 pi u2`` on the unit disk, and the disk
    lifts to the hemisphere, which is what ``cosine_direction`` in ``rt_gi.slang`` does about a normal.
    """
    u = rng.random((count, 2))
    across = np.sqrt(u[:, 0])
    turn = 2.0 * np.pi * u[:, 1]
    return np.stack([across * np.cos(turn), across * np.sin(turn), np.sqrt(np.maximum(1.0 - u[:, 0], 0.0))], axis=1)


def form_factor(distance: float = DISTANCE, width: float = WIDTH, height: float = HEIGHT) -> float:
    """The form factor from the floor point to the wall: the share of its cosine-weighted hemisphere the wall covers.

    The wall is a polygon, and the form factor of a polygon seen from a point is the sum over its edges of the angle the edge
    subtends at the point times the component of the edge plane's normal along the point's normal, over ``2 pi``.
    """
    corners = np.array([(distance, -width / 2.0, 0.0), (distance, width / 2.0, 0.0),
                        (distance, width / 2.0, height), (distance, -width / 2.0, height)])
    unit = corners / np.linalg.norm(corners, axis=1)[:, None]
    total = 0.0
    for here, there in zip(unit, np.roll(unit, -1, axis=0), strict=True):
        angle = np.arccos(np.clip(here @ there, -1.0, 1.0))
        plane = np.cross(here, there)
        total += angle * plane[2] / np.linalg.norm(plane)
    return abs(float(total)) / (2.0 * np.pi)


def hits_wall(directions: Array, distance: float = DISTANCE, width: float = WIDTH, height: float = HEIGHT) -> NDArray[np.bool_]:
    """Whether each ray from the origin along ``directions`` meets the wall."""
    toward = directions[:, 0] > 1e-9
    safe = np.where(toward, directions[:, 0], 1.0)
    along = distance / safe
    y = directions[:, 1] * along
    z = directions[:, 2] * along
    return toward & (np.abs(y) <= width / 2.0) & (z >= 0.0) & (z <= height)


def estimates(rays: int, trials: int, rng: np.random.Generator, radiance: float = 1.0) -> Array:
    """``trials`` independent estimates of the light the point receives, each the mean of ``rays`` rays: a ray that meets the wall brings ``radiance``."""
    found = hits_wall(cosine_directions(rays * trials, rng)).reshape(trials, rays)
    return radiance * found.mean(axis=1)


def spread(rays: int, trials: int = 20000, seed: int = 1) -> tuple[float, float]:
    """The mean and the standard deviation of ``trials`` estimates of ``rays`` rays each."""
    values = estimates(rays, trials, np.random.default_rng(seed))
    return float(values.mean()), float(values.std())


def main() -> None:
    """Print the analytic form factor and the spread of the estimate with 1, 4 and 16 rays."""
    exact = form_factor()
    print('form factor F = %.4f (radiance the point receives from a wall of radiance 1)' % exact)
    print('%6s %10s %10s %12s %14s' % ('rays', 'mean', 'std', 'std / F', 'sqrt(F(1-F)/n)'))
    for rays in (1, 4, 16):
        mean, std = spread(rays)
        print('%6d %10.4f %10.4f %12.3f %14.4f' % (rays, mean, std, std / exact, np.sqrt(exact * (1.0 - exact) / rays)))


if __name__ == '__main__':
    main()
