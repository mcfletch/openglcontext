"""Keeping ground cover off a road: :class:`RoadClearance` answers which places are on one.

A splat control map says where cover grows a texel at a time, and a texel of a
large landscape is wider than a lane. This reads the road's own line, so the
verge is where the road is::

    cover.holes = either(tunnel_mouths, RoadClearance([(centreline, 6.0)], closed=True))

Both are plain data, so a cover that scatters in another process can carry them.
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

import numpy as np

__all__ = ['RoadClearance', 'either']

#: The side of a cell of the index over the road's segments, in metres.
CELL = 32.0


class RoadClearance:
    """Which places are within a road's reach: ``clearance(x, z) -> mask``.

    ``roads`` holds ``(centreline, reach)`` or ``(centreline, reach, on_ground)``
    for each road: (N,3) points, the metres either side of the line to keep
    clear (one figure, or one for each point), and a flag for each point saying the road lies on the land there. A
    segment with either end off it (a deck or a bore) clears nothing.
    ``closed`` joins each road's last point to its first.
    """

    def __init__(self, roads: Sequence[Sequence[Any]], closed: bool = False) -> None:
        starts, ends, reaches = [], [], []
        for road in roads:
            line = np.asarray(road[0], dtype='d').reshape(-1, 3)[:, [0, 2]]
            reach = np.broadcast_to(np.asarray(road[1], dtype='d'), (len(line),))
            if not (reach > 0.0).all():
                raise ValueError('a road is cleared for a distance in metres, not %r' % (road[1],))
            lies = (np.ones(len(line), bool) if len(road) < 3
                    else np.asarray(road[2], dtype=bool).reshape(len(line)))
            after = np.roll(line, -1, axis=0)
            used = lies & np.roll(lies, -1)
            if not closed:
                used[-1] = False
            starts.append(line[used])
            ends.append(after[used])
            reaches.append(np.maximum(reach, np.roll(reach, -1))[used])
        self._start = np.concatenate(starts) if starts else np.zeros((0, 2))
        self._end = np.concatenate(ends) if ends else np.zeros((0, 2))
        self._reach = np.concatenate(reaches) if reaches else np.zeros(0)
        cells: dict[tuple[int, int], list[int]] = {}
        low = np.floor((np.minimum(self._start, self._end) - self._reach[:, None]) / CELL).astype(int)
        high = np.floor((np.maximum(self._start, self._end) + self._reach[:, None]) / CELL).astype(int)
        for segment, ((left, top), (right, bottom)) in enumerate(zip(low, high, strict=True)):
            for column in range(left, right + 1):
                for row in range(top, bottom + 1):
                    cells.setdefault((column, row), []).append(segment)
        self._cells = {cell: np.array(found) for cell, found in cells.items()}

    def __call__(self, x: Any, z: Any) -> np.ndarray:
        x, z = np.broadcast_arrays(np.asarray(x, dtype='d'), np.asarray(z, dtype='d'))
        points = np.stack([x.ravel(), z.ravel()], axis=-1)
        found = np.zeros(len(points), bool)
        where, which = np.unique(np.floor(points / CELL).astype(int), axis=0, return_inverse=True)
        for index, (column, row) in enumerate(where):
            segments = self._cells.get((int(column), int(row)))
            if segments is None:
                continue
            here = np.flatnonzero(which.ravel() == index)
            start, along = self._start[segments], self._end[segments] - self._start[segments]
            out = points[here, None, :] - start
            share = np.clip((out * along).sum(-1) / np.maximum((along * along).sum(-1), 1e-12), 0.0, 1.0)
            away = out - share[..., None] * along
            found[here] = (np.hypot(away[..., 0], away[..., 1]) <= self._reach[segments]).any(axis=1)
        return found.reshape(x.shape)


class _Either:
    def __init__(self, masks: Sequence[Callable[[Any, Any], Any]]) -> None:
        self.masks = tuple(masks)

    def __call__(self, x: Any, z: Any) -> np.ndarray:
        found = np.zeros(np.broadcast(np.asarray(x), np.asarray(z)).shape, bool)
        for mask in self.masks:
            found = found | np.asarray(mask(x, z), dtype=bool)
        return found


def either(*masks: Callable[[Any, Any], Any] | None) -> Callable[[Any, Any], np.ndarray]:
    """A mask that is true where any of ``masks`` is; a None among them is left out."""
    return _Either([mask for mask in masks if mask is not None])
