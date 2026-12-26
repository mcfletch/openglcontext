"""Finding the plants near a camera, or in its view, without a test of every plant in the world.

A world's forest is a table of hundreds of thousands of trees, of which a frame draws those within reach. :class:`PlantPatches` sorts a
table by squares of ground once. A question is then asked of the squares first, and of the plants of those squares it could be true of:

    >>> import numpy as np
    >>> trees = np.array([(0, 0, 0), (500, 0, 0), (12, 0, 5)], 'f4')
    >>> PlantPatches(trees).within(0.0, 0.0, 20.0)
    array([0, 2])

The answers are row numbers of the table, ascending. No scenegraph and no graphics API.
"""
from __future__ import annotations

from typing import Any

import numpy as np

__all__ = ['PATCH_METRES', 'PlantPatches']

#: How wide a patch of ground is, in metres: narrow beside the reach of a forest's cards, and wide enough to hold tens of trees.
PATCH_METRES = 48.0


class PlantPatches:
    """The rows of ``positions``, an (N, 3) table of where plants stand, by the ``size`` metre square of ground each is on.

    The table is held and not copied, and is not to be edited in place.
    """

    def __init__(self, positions: Any, size: float = PATCH_METRES) -> None:
        self.positions = np.asarray(positions)
        if self.positions.ndim != 2 or self.positions.shape[1] != 3:
            raise ValueError('a table of plants is (N, 3), not %r' % (self.positions.shape,))
        #: How many plants the last question tested one by one.
        self.tested = 0
        if not np.isfinite(self.positions).all():
            raise ValueError('a plant stands at a finite position')
        cell = np.floor(self.positions[:, [0, 2]] / float(size))
        self._order = np.lexsort((cell[:, 1], cell[:, 0]))
        placed, cell = self.positions[self._order], cell[self._order]
        new = np.ones(len(placed), bool)
        new[1:] = (cell[1:] != cell[:-1]).any(axis=1)
        self._starts = np.flatnonzero(new)
        self._sizes = np.diff(np.append(self._starts, len(placed)))
        if len(placed):
            self._low = np.minimum.reduceat(placed, self._starts).astype('d')
            self._high = np.maximum.reduceat(placed, self._starts).astype('d')
        else:
            self._low = self._high = np.zeros((0, 3))

    @property
    def count(self) -> int:
        """How many patches of ground have a plant on them."""
        return len(self._starts)

    def within(self, x: float, z: float, reach: float) -> np.ndarray:
        """The plants no further than ``reach`` from ``(x, z)``, across the ground."""
        rows = self._rows(self._nearest(x, z) <= reach * reach)
        return np.sort(rows[self._away(rows, x, z) <= reach * reach])

    def in_view(self, at: np.ndarray, reach: float, planes: np.ndarray, margin: float, spread: float, always: float) -> np.ndarray:
        """The plants no further than ``reach`` from ``at`` that are inside ``planes`` or within ``always`` metres.

        ``planes`` is (P, 4), facing inwards. A plant counts as inside a plane it is outside by up to ``margin`` metres, and by
        ``spread`` more for each metre it is away across the ground.
        """
        x, z = float(at[0]), float(at[2])
        nearest = self._nearest(x, z)
        corner = np.maximum(np.abs(self._low[:, [0, 2]] - (x, z)), np.abs(self._high[:, [0, 2]] - (x, z)))
        slack = margin + spread * np.hypot(corner[:, 0], corner[:, 1])
        centre, half = (self._low + self._high) / 2.0, (self._high - self._low) / 2.0
        inside = nearest <= always * always
        reached = nearest <= reach * reach
        facing = np.ones(len(nearest), bool)
        for plane in planes:
            facing &= _beyond(centre, plane) + _beyond(half, np.append(np.abs(plane[:3]), 0.0)) >= -slack
        rows = self._rows(reached & (inside | facing))
        away = self._away(rows, x, z)
        keep = away <= reach * reach
        rows, away = rows[keep], away[keep]
        points = self.positions[rows]
        slack = margin + spread * np.sqrt(away)
        seen = np.ones(len(rows), bool)
        for plane in planes:
            seen &= _beyond(points, plane) >= -slack
        return np.sort(rows[seen | (away <= always * always)])

    def _nearest(self, x: float, z: float) -> np.ndarray:
        """The square of how far each patch's nearest corner or side is, across the ground."""
        dx = np.maximum(np.maximum(self._low[:, 0] - x, x - self._high[:, 0]), 0.0)
        dz = np.maximum(np.maximum(self._low[:, 2] - z, z - self._high[:, 2]), 0.0)
        found: np.ndarray = dx * dx + dz * dz
        return found

    def _away(self, rows: np.ndarray, x: float, z: float) -> np.ndarray:
        """The square of how far each of ``rows`` is, across the ground."""
        dx, dz = self.positions[rows, 0] - np.float64(x), self.positions[rows, 2] - np.float64(z)
        found: np.ndarray = dx * dx + dz * dz
        return found

    def _rows(self, patches: np.ndarray) -> np.ndarray:
        """The rows of the table on ``patches``, a mask."""
        starts, sizes = self._starts[patches], self._sizes[patches]
        ends = np.cumsum(sizes)
        self.tested = int(ends[-1]) if len(ends) else 0
        found: np.ndarray = self._order[np.arange(self.tested) + np.repeat(starts - ends + sizes, sizes)]
        return found


def _beyond(points: np.ndarray, plane: np.ndarray) -> np.ndarray:
    """How far each of ``points`` is on the inner side of ``plane``.

    Column by column, where ``points @ plane`` over a large table starts the threads of the linear algebra library, which go on
    using every core for some time after each product.
    """
    found: np.ndarray = points[:, 0] * plane[0] + points[:, 1] * plane[1] + points[:, 2] * plane[2] + plane[3]
    return found
