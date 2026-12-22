"""The frustum cull of ``shaders/slang/vegetation_cull.slang`` in NumPy. Each instance is tested once, and the survivors are compacted into a list with a count.

A staged set is rows of six floats: ``x, y, z, yaw, scale, shade``.  The compute pass gives each row a thread.  The thread boxes the instance
(``reach`` sideways of its base point, ``rise`` above it and ``drop`` below it, each times the scale), rejects it if the box is outside the layer's disc
or entirely behind one of the view's planes, and otherwise takes the next place in the output with an atomic add and copies the row there.  The add
returns places in whatever order the threads reach it, so the order of the output is not defined; the count is.

Planes are the six planes of the camera's view-projection matrix, each keeping the points where ``dot(n, p) + d >= 0``.  The box test is the one
Assarsson and Moeller describe: a box is behind a plane when the corner furthest in front of the plane is still behind it, and that corner's distance
is ``dot(n, centre) + d + dot(|n|, half_extent)``.  The loop version in this module tests all eight corners and gives the same answer.

Run it with ``python docs/guide/examples/animation_cull.py``.
"""
from __future__ import annotations

import itertools
import math
from typing import NamedTuple

import numpy as np

__all__ = ['Cull', 'cull_loop', 'cull_vectorised', 'compact', 'look_matrix', 'main', 'perspective', 'planes_of', 'rows']

#: Floats of one staged row: ``x, y, z, yaw, scale, shade``.
ROW = 6
#: Threads of a work group; the pass dispatches ``ceil(count / GROUP)`` groups.
GROUP = 64


class Cull(NamedTuple):
    """What the pass is given: the view's planes, the instance's box in units of its scale and the layer's disc.

    ``extent`` is ``(reach, rise, drop)`` and ``disc`` is ``(x, z, radius)`` or None for no disc.
    """

    planes: np.ndarray
    extent: tuple[float, float, float]
    disc: tuple[float, float, float] | None = None


def rows(count: int, side: float = 2000.0, seed: int = 5) -> np.ndarray:
    """``count`` rows spread over a square ``side`` metres across, centred on the origin, standing on a ground that rises and falls by up to 20 m."""
    rng = np.random.default_rng(seed)
    staged = np.zeros((count, ROW))
    staged[:, 0] = rng.uniform(-side / 2, side / 2, count)
    staged[:, 2] = rng.uniform(-side / 2, side / 2, count)
    staged[:, 1] = 20.0 * np.sin(staged[:, 0] / 90.0) * np.cos(staged[:, 2] / 70.0)
    staged[:, 3] = rng.uniform(0.0, 2.0 * math.pi, count)
    staged[:, 4] = rng.uniform(0.7, 1.4, count)
    staged[:, 5] = rng.uniform(0.0, 1.0, count)
    return staged


def perspective(fov: float, aspect: float, near: float, far: float) -> np.ndarray:
    """An OpenGL projection as a row-vector matrix: ``clip = p * M``, with the eye looking down -z, ``fov`` the vertical angle in radians."""
    f = 1.0 / math.tan(fov / 2.0)
    matrix = np.zeros((4, 4))
    matrix[0, 0] = f / aspect
    matrix[1, 1] = f
    matrix[2, 2] = (far + near) / (near - far)
    matrix[2, 3] = -1.0
    matrix[3, 2] = 2.0 * far * near / (near - far)
    return matrix


def look_matrix(position: tuple[float, float, float], yaw: float) -> np.ndarray:
    """The row-vector view matrix of an eye at ``position`` turned ``yaw`` radians about +y (0 looks down -z)."""
    move = np.eye(4)
    move[3, :3] = -np.asarray(position)
    cos, sin = math.cos(-yaw), math.sin(-yaw)
    turn = np.eye(4)
    turn[0, 0], turn[0, 2], turn[2, 0], turn[2, 2] = cos, -sin, sin, cos
    return move @ turn


def planes_of(view_projection: np.ndarray) -> np.ndarray:
    """The six normalised planes of a row-vector view-projection matrix, ``(6, 4)`` as ``(a, b, c, d)``, each keeping ``dot(n, p) + d >= 0``.

    A point is inside when ``-w <= x, y, z <= w`` in clip space, and each bound is a sum or difference of two columns of the matrix.  The order is
    that of ``Frustum.fromViewingMatrix`` of ``OpenGLContext/frustum.py``: right, left, bottom, top, far, near.
    """
    columns = view_projection.T
    planes = np.stack([columns[3] - columns[0], columns[3] + columns[0], columns[3] + columns[1], columns[3] - columns[1],
                       columns[3] - columns[2], columns[3] + columns[2]])
    return np.asarray(planes / np.linalg.norm(planes[:, :3], axis=1, keepdims=True))


def cull_vectorised(staged: np.ndarray, cull: Cull) -> np.ndarray:
    """For each row, whether the compute pass keeps it: the work of every thread at once."""
    scale = np.abs(staged[:, 4])
    reach, rise, drop = (value * scale for value in cull.extent)
    keep = np.ones(len(staged), dtype=bool)
    if cull.disc is not None:
        centre = np.array(cull.disc[:2])
        keep &= np.hypot(*(staged[:, [0, 2]] - centre).T) - reach <= cull.disc[2]
    centre3 = staged[:, :3] + np.stack([np.zeros_like(rise), 0.5 * (rise - drop), np.zeros_like(rise)], axis=1)
    half = np.stack([reach, 0.5 * (rise + drop), reach], axis=1)
    for plane in cull.planes:
        front = centre3 @ plane[:3] + plane[3] + half @ np.abs(plane[:3])
        keep &= front >= 0.0
    return keep


def cull_loop(staged: np.ndarray, cull: Cull) -> np.ndarray:
    """The same decision for each row from the eight corners of its box, one instance and one plane at a time."""
    keep = np.zeros(len(staged), dtype=bool)
    for at, row in enumerate(staged):
        scale = abs(row[4])
        reach, rise, drop = (value * scale for value in cull.extent)
        if cull.disc is not None and math.hypot(row[0] - cull.disc[0], row[2] - cull.disc[1]) - reach > cull.disc[2]:
            continue
        corners = [row[:3] + (sx * reach, y, sz * reach) for sx, sz in itertools.product((-1.0, 1.0), repeat=2) for y in (rise, -drop)]
        keep[at] = all(any(np.dot(plane[:3], corner) + plane[3] >= 0.0 for corner in corners) for plane in cull.planes)
    return keep


def compact(staged: np.ndarray, keep: np.ndarray, seed: int = 0) -> tuple[np.ndarray, int]:
    """The rows the pass writes to its output buffer and the instance count of the draw command.

    Threads reach the atomic counter in an order the device chooses, so the survivors are placed in a random order here.
    """
    survivors = staged[keep]
    order = np.random.default_rng(seed).permutation(len(survivors))
    return survivors[order], len(survivors)


def main() -> None:
    """Cull 100,000 instances from an eye at the middle of a 2 km square, looking along -z with a 70 degree view, and print what the pass keeps."""
    staged = rows(100_000)
    view = look_matrix((0.0, 2.0, 0.0), 0.0)
    cull = Cull(planes_of(view @ perspective(math.radians(70.0), 16.0 / 9.0, 0.1, 600.0)), (3.0, 12.0, 0.0))
    keep = cull_vectorised(staged, cull)
    kept, count = compact(staged, keep)
    print('%d instances, %d work groups of %d threads' % (len(staged), -(-len(staged) // GROUP), GROUP))
    print('kept %d (%.1f per cent); the draw command counts %d instances' % (keep.sum(), 100.0 * keep.mean(), count))
    sample = staged[:2000]
    agree = bool((cull_vectorised(sample, cull) == cull_loop(sample, cull)).all())
    print('the loop over eight corners keeps the same instances as the plane test on the first 2000: %s' % agree)
    disc = Cull(cull.planes, cull.extent, (0.0, -100.0, 150.0))
    print('with a disc of 150 m at 100 m ahead of the eye the pass keeps %d' % cull_vectorised(staged, disc).sum())
    del kept


if __name__ == '__main__':
    main()
