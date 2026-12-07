"""A grid of square tiles on the ground plane: each tile's key, its place and bounds, and the tiles near a point.  No GL.

A world streamed as tiles (:mod:`OpenGLContext.scenegraph.generatedtiles`) needs a generator that names the tiles near the camera.
:class:`TileGrid` is that arithmetic for a square grid.  A key is ``(i, j)``: the tile whose ground square runs from ``i * edge`` to
``(i + 1) * edge`` along x and from ``j * edge`` to ``(j + 1) * edge`` along z, measured from the grid's ``origin``.  y is up.  A tile's
local origin is the middle of its square at the ground height of the grid, so a tile builds its geometry around that point and keeps its
vertices small whatever its distance from the world's origin.
"""
from __future__ import annotations

import math
from typing import NamedTuple

import numpy as np

from OpenGLContext.loaders.tiles3d.boundingvolume import BoxBV

__all__ = ['TileGrid', 'TileKey']

#: The name of a tile of a :class:`TileGrid`.
TileKey = tuple[int, int]


class _Extent(NamedTuple):
    """The ground square of a tile: x from, x to, z from, z to."""

    x0: float
    x1: float
    z0: float
    z1: float


class TileGrid:
    """Square tiles ``edge`` metres across, in a grid whose key ``(0, 0)`` starts at ``origin`` (x, z).

    ``floor`` and ``ceiling`` are the lowest and highest y any tile holds, which the bounding volume of a tile spans.
    """

    def __init__(self, edge: float, origin: tuple[float, float] = (0.0, 0.0), floor: float = -20.0, ceiling: float = 400.0) -> None:
        if not edge > 0.0:
            raise ValueError('a tile has a positive edge, not %r' % (edge,))
        if not ceiling > floor:
            raise ValueError('the ceiling (%r) is above the floor (%r)' % (ceiling, floor))
        self.edge = float(edge)
        self.origin_xz = (float(origin[0]), float(origin[1]))
        self.floor = float(floor)
        self.ceiling = float(ceiling)

    def key_of(self, x: float, z: float) -> TileKey:
        """The tile whose ground square holds the point ``x, z``."""
        return (math.floor((x - self.origin_xz[0]) / self.edge), math.floor((z - self.origin_xz[1]) / self.edge))

    def extent(self, key: TileKey) -> _Extent:
        """The ground square of ``key``."""
        x0 = self.origin_xz[0] + key[0] * self.edge
        z0 = self.origin_xz[1] + key[1] * self.edge
        return _Extent(x0, x0 + self.edge, z0, z0 + self.edge)

    def centre(self, key: TileKey) -> tuple[float, float]:
        """The middle of ``key``'s ground square, ``(x, z)``."""
        box = self.extent(key)
        return ((box.x0 + box.x1) / 2.0, (box.z0 + box.z1) / 2.0)

    def origin(self, key: TileKey) -> tuple[float, float, float]:
        """The world position of ``key``'s local origin: the middle of its square, at y 0."""
        x, z = self.centre(key)
        return (x, 0.0, z)

    def bounds(self, key: TileKey) -> BoxBV:
        """``key``'s bounding volume in world coordinates: its square, from the grid's floor to its ceiling."""
        x, z = self.centre(key)
        half = self.edge / 2.0
        return BoxBV((x, (self.floor + self.ceiling) / 2.0, z), [[half, 0.0, 0.0], [0.0, (self.ceiling - self.floor) / 2.0, 0.0], [0.0, 0.0, half]])

    def distance(self, key: TileKey, point: np.ndarray | tuple[float, ...]) -> float:
        """How far the ground point under ``point`` is from the nearest edge of ``key``'s square, 0 inside it."""
        box = self.extent(key)
        dx = max(box.x0 - point[0], 0.0, point[0] - box.x1)
        dz = max(box.z0 - point[2], 0.0, point[2] - box.z1)
        return math.hypot(dx, dz)

    def keys_near(self, point: np.ndarray | tuple[float, ...], radius: float) -> list[TileKey]:
        """The tiles whose squares come within ``radius`` metres of the ground under ``point`` (x, y, z), nearest first."""
        first = self.key_of(point[0] - radius, point[2] - radius)
        last = self.key_of(point[0] + radius, point[2] + radius)
        found = [(self.distance((i, j), point), i, j) for i in range(first[0], last[0] + 1) for j in range(first[1], last[1] + 1)]
        return [(i, j) for distance, i, j in sorted(found) if distance <= radius]

    def window(self, point: np.ndarray | tuple[float, ...], count: int) -> list[TileKey]:
        """The ``count`` by ``count`` tiles around the ground under ``point``, nearest first.

        An odd ``count`` is centred on the tile holding the point; an even one on the corner of the tiles nearest to it.
        """
        if count < 1:
            raise ValueError('a window holds at least one tile, not %r' % (count,))
        cx = (point[0] - self.origin_xz[0]) / self.edge
        cz = (point[2] - self.origin_xz[1]) / self.edge
        if count % 2:
            first = (math.floor(cx) - count // 2, math.floor(cz) - count // 2)
        else:
            first = (round(cx) - count // 2, round(cz) - count // 2)
        keys = [(first[0] + i, first[1] + j) for i in range(count) for j in range(count)]
        return sorted(keys, key=lambda key: (self.distance(key, point), key))
