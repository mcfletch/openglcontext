"""A ray marched through a nearest-depth pyramid, checked against a march that visits every cell.

``march_pyramid`` is ``march_pyramid`` of ``OpenGLContext/shaders/slang/_ssr_march.slang`` over a NumPy depth array: the ray is a segment
in the screen's ``(x, y, depth)`` space, a level of the traversal holds the least depth of each ``2**level`` by ``2**level`` block of
the depth, and the ray crosses empty space on the high levels and descends where it passes behind a block's nearest surface.
``march_cells`` visits the cells of the full-size depth one at a time.  Both return the cell where the ray first reaches a surface,
and :func:`compare` counts how often they agree and how many steps each took.

Run it: ``python docs/guide/examples/reflections_hiz_march.py``.
"""
from __future__ import annotations

import math
from typing import NamedTuple, Optional

import numpy as np

__all__ = ['Hit', 'compare', 'depth_field', 'levels_of', 'main', 'march_cells', 'march_pyramid', 'start_level']

#: The most steps the pyramid march takes, as ``MAX_ITERATIONS`` of ``_ssr_march.slang``.
MAX_ITERATIONS = 64
#: The level the march starts on: the ray's first cell is the ``2**start_level`` block that holds its start.
START_LEVEL = 2
#: How far past a cell's boundary the ray is put, in the screen's units (``1e-5`` in ``to_cell_boundary``).
NUDGE = 1e-5


class Hit(NamedTuple):
    """Where a march ended: the cell ``(column, row)`` of the full-size depth, or None where the ray found no surface, and the steps taken."""

    cell: Optional[tuple[int, int]]
    steps: int


def depth_field(size: int = 128, seed: int = 3) -> np.ndarray:
    """A ``size`` by ``size`` depth in [0.2, 0.9] of smooth hills with a few flat-topped blocks, rows counted from the top of the array."""
    rng = np.random.default_rng(seed)
    coarse = rng.random((9, 9))
    # bilinear upsample of the coarse grid
    axis = np.linspace(0.0, 8.0, size)
    low = np.floor(axis).astype(int).clip(0, 7)
    frac = axis - low
    rows = coarse[low] * (1.0 - frac)[:, None] + coarse[low + 1] * frac[:, None]
    field = rows[:, low] * (1.0 - frac)[None, :] + rows[:, low + 1] * frac[None, :]
    depth = 0.35 + 0.45 * field
    for _ in range(6):
        x, y = rng.integers(0, size - 16, 2)
        w, h = rng.integers(6, 16, 2)
        depth[y:y + h, x:x + w] = depth[y:y + h, x:x + w].min() - 0.08
    return np.asarray(np.clip(depth, 0.2, 0.9))


def levels_of(depth: np.ndarray) -> list[np.ndarray]:
    """The traversal's levels of a power-of-two ``depth``: level 0 is the depth, level ``n`` the least depth of each ``2**n`` block."""
    levels = [depth]
    while levels[-1].shape[0] > 1:
        below = levels[-1]
        levels.append(below.reshape(below.shape[0] // 2, 2, below.shape[1] // 2, 2).min(axis=(1, 3)))
    return levels


def start_level(levels: list[np.ndarray]) -> int:
    """The level the march starts on: 2, or the top where the pyramid has fewer levels."""
    return min(START_LEVEL, len(levels) - 1)


def _to_cell_boundary(o: np.ndarray, d: np.ndarray, cell: np.ndarray, cells: float, direction: np.ndarray) -> np.ndarray:
    """The point where the ray from ``o`` along ``d`` leaves ``cell``, put a little past the boundary."""
    boundary = (cell + np.maximum(direction, 0.0)) / cells + direction * NUDGE
    with np.errstate(divide='ignore', invalid='ignore'):
        t = np.where(d[:2] != 0.0, (boundary - o[:2]) / d[:2], np.inf)
    return np.asarray(o + d * t.min())


def march_pyramid(levels: list[np.ndarray], s0: np.ndarray, s1: np.ndarray, iterations: int = MAX_ITERATIONS) -> Hit:
    """Walk the segment ``s0`` to ``s1`` (screen ``x``, ``y`` and depth in [0, 1], depth increasing along it) through ``levels``.

    The ray starts at the boundary of the start level's cell that holds ``s0``.  On a level it either crosses the cell (where its depth is
    before the cell's nearest surface, going up two levels and down one) or moves to the nearest surface's depth and descends.  It hits on
    leaving level 0 with the ray at or behind the cell's depth.
    """
    d = s1 - s0
    top = len(levels) - 1
    direction = np.where(d[:2] >= 0.0, 1.0, -1.0)
    level = start_level(levels)
    cells = float(levels[level].shape[1])
    ray = _to_cell_boundary(s0, d, np.floor(s0[:2] * cells), cells, direction)
    steps = 0
    for _ in range(min(iterations, MAX_ITERATIONS)):
        if level < 0 or np.any(ray[:2] < 0.0) or np.any(ray[:2] >= 1.0) or ray[2] >= 1.0 or np.dot(ray - s1, d) > 0.0:
            break
        steps += 1
        cells = float(levels[level].shape[1])
        old_cell = np.floor(ray[:2] * cells)
        nearest = levels[level][min(int(old_cell[1]), levels[level].shape[0] - 1), min(int(old_cell[0]), levels[level].shape[1] - 1)]
        nxt = ray
        if nearest > ray[2]:
            nxt = ray + d * ((nearest - ray[2]) / d[2])
        if np.any(old_cell != np.floor(nxt[:2] * cells)):
            nxt = _to_cell_boundary(ray, d, old_cell, cells, direction)
            level = min(top, level + 2)
        ray = nxt
        level -= 1
    size = levels[0].shape[0]
    if level < 0 and np.all(ray[:2] >= 0.0) and np.all(ray[:2] < 1.0):
        column, row = (np.floor(ray[:2] * size).astype(int)).clip(0, size - 1)
        return Hit((int(column), int(row)), steps)
    return Hit(None, steps)


def march_cells(depth: np.ndarray, s0: np.ndarray, s1: np.ndarray, block: int = 2 ** START_LEVEL) -> Hit:
    """The first cell of ``depth`` after ``s0``'s ``block`` by ``block`` cell whose depth the ray reaches before it leaves the cell.

    The cells along the segment are visited in order, each once, with the exact times the ray crosses their edges.  The result is the
    cell the pyramid march must report; its steps are the cells visited.
    """
    size = depth.shape[0]
    d = s1 - s0
    cell = np.floor(s0[:2] * size).astype(int)
    first = (cell // block) * block
    # the time the ray leaves the start block
    t_leave = float(_to_cell_boundary(s0, d, np.floor(s0[:2] * size / block), size / block, np.where(d[:2] >= 0.0, 1.0, -1.0))[2] - s0[2]) / d[2]
    t = max(t_leave, 0.0)
    steps = 0
    if t >= 1.0:
        return Hit(None, 0)
    point = s0 + d * t
    while t < 1.0:
        if np.any(point[:2] < 0.0) or np.any(point[:2] >= 1.0) or point[2] >= 1.0:
            return Hit(None, steps)
        cell = np.floor(point[:2] * size).astype(int).clip(0, size - 1)
        # the time the ray leaves this cell
        with np.errstate(divide='ignore', invalid='ignore'):
            edge = np.where(d[:2] > 0.0, (cell + 1) / size, cell / size)
            times = np.where(d[:2] != 0.0, (edge - s0[:2]) / d[:2], np.inf)
        t_out = min(float(times.min()), 1.0)
        steps += 1
        if s0[2] + d[2] * t_out >= depth[cell[1], cell[0]] and not (first[0] <= cell[0] < first[0] + block and first[1] <= cell[1] < first[1] + block):
            return Hit((int(cell[0]), int(cell[1])), steps)
        t = t_out + NUDGE / max(float(np.abs(d[:2]).max()), 1e-12)
        point = s0 + d * t
    return Hit(None, steps)


def compare(rays: int = 400, size: int = 128, seed: int = 3) -> dict[str, float]:
    """March ``rays`` random rays over :func:`depth_field` both ways and count: ``agree`` (the same cell or both no hit), ``hit`` (the share that hit),
    ``pyramid_steps`` and ``cell_steps`` (means over the rays that hit).
    """
    depth = depth_field(size, seed)
    levels = levels_of(depth)
    rng = np.random.default_rng(seed + 100)
    agree = hits = 0
    steps_pyramid: list[int] = []
    steps_cells: list[int] = []
    for _ in range(rays):
        start = rng.random(2) * 0.6 + 0.2
        z0 = max(float(depth[int(start[1] * size), int(start[0] * size)]) - 0.05 - 0.15 * rng.random(), 0.0)
        angle = rng.random() * 2.0 * math.pi
        length = 0.3 + 0.7 * rng.random()
        s0 = np.array([start[0], start[1], z0])
        s1 = np.array([start[0] + math.cos(angle) * length, start[1] + math.sin(angle) * length, z0 + (0.02 + 0.2 * rng.random())])
        found = march_pyramid(levels, s0, s1)
        walked = march_cells(depth, s0, s1)
        agree += found.cell == walked.cell
        if walked.cell is not None:
            hits += 1
            steps_pyramid.append(found.steps)
            steps_cells.append(walked.steps)
    return {'agree': agree / rays, 'hit': hits / rays,
            'pyramid_steps': float(np.mean(steps_pyramid)) if steps_pyramid else 0.0,
            'cell_steps': float(np.mean(steps_cells)) if steps_cells else 0.0}


def main() -> None:
    """Print, for depth fields of 64 to 512 texels across, the agreement of the two marches and the steps each takes over 300 rays."""
    print('size  agree   hit   pyramid steps   cells visited')
    for size in (64, 128, 256, 512):
        found = compare(rays=300, size=size)
        print('%4d  %5.1f%%  %4.1f%%  %13.1f  %14.1f' % (size, 100.0 * found['agree'], 100.0 * found['hit'], found['pyramid_steps'], found['cell_steps']))


if __name__ == '__main__':
    main()
