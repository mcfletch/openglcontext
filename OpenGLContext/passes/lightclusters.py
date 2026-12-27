"""The point and spot lights of a scene listed by the cells of a grid -- no GL

A point or spot light with a `radius`, or a glTF `range`, lights nothing past
that distance, so a fragment needs only the lights whose sphere reaches it.
:class:`LightGrid` divides the world into cubic cells and lists, for each cell,
the lights that reach it; the lit shader (``shaders/_clusters_inc.glsl``) finds
the fragment's cell and loops over that list.

The grid is in world coordinates, so one grid serves every view of a frame and
is built again only when a light moves or its reach changes. A scene may spread
further than a table can have a bucket for each cell: the cell's coordinates
are then taken modulo the table's size, and cells that far apart share a
bucket. A shared bucket lists the lights of both, and the shader's own distance
test discards the ones that do not reach.

A light with no reach, or one wide enough to cover thousands of cells, is
listed once, for every fragment.

See ``docs/pbr.rst#many-lights``.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, cast

import numpy as np

__all__ = ['MAX_ENTRIES', 'MAX_GRID_BITS', 'RECORD_TEXELS', 'LightGrid', 'PackedLights', 'pack']

#: Texels of the buffer each light's record takes; _clusters_inc.glsl reads them.
RECORD_TEXELS = 6

#: The table of cells has at most 2 ** this many buckets.
MAX_GRID_BITS = 15

#: The most (cell, light) entries a grid lists; the cells are made larger past
#: it. With the table above and 1024 records, the texels stay within the
#: 65536 every GL 3.3 and ES 3.2 texel buffer holds.
MAX_ENTRIES = 160_000

#: A light covering more cells than this is listed for every fragment.
_MAX_CELLS = 4096

#: The side of a cell, as a share of the median reach.
_CELL_PER_REACH = 0.5

#: The least side of a cell, in world units.
_SMALLEST_CELL = 1e-3

#: Past this a coordinate or a reach has no cell: its light is listed for every
#: fragment, or for none where it is not a number.
_FARTHEST = 1e12


@dataclass(frozen=True)
class LightGrid:
    """Which lights reach each cell of a wrapping grid over the world

    A cell is `cell` units on a side, counted from `origin`; cells from `low`
    to `high` on each axis hold lights, and no cell outside them does. A cell's
    bucket is its coordinates modulo ``2 ** bits`` on each axis. Bucket `b`
    lists ``entries[firsts[b]:firsts[b] + counts[b]]``, and `everywhere` lists
    the lights every point is given besides.
    """

    origin: np.ndarray
    cell: float
    low: np.ndarray
    high: np.ndarray
    bits: tuple[int, int, int]
    everywhere: np.ndarray
    firsts: np.ndarray
    counts: np.ndarray
    entries: np.ndarray

    @classmethod
    def build(cls, positions: Any, reaches: Any) -> LightGrid:
        """The grid for lights at `positions`, (N, 3) in the world, reaching `reaches`

        A reach of infinity is a light with none. A light whose position or
        reach is not a number lights nothing and is left out.
        """
        positions = np.asarray(positions, dtype=np.float64).reshape(-1, 3)
        reaches = np.asarray(reaches, dtype=np.float64).reshape(-1)
        placed = np.all(np.isfinite(positions), axis=1) & ~np.isnan(reaches) & (reaches >= 0.0)
        bounded = placed & (reaches < _FARTHEST)
        bounded[placed] &= np.all(np.abs(positions[placed]) < _FARTHEST, axis=1)
        everywhere = np.nonzero(placed & ~bounded)[0]
        index = np.nonzero(bounded)[0]
        if not index.size:
            return cls._empty(everywhere)
        centres, radii = positions[index], reaches[index]
        # No finer than leaves a cell's number room in the shader's 32 bits.
        spread = float(np.ptp(centres, axis=0).max())
        cell = max(float(np.median(radii)) * _CELL_PER_REACH, _SMALLEST_CELL, spread * 1e-8)
        origin = np.floor((centres.min(axis=0) + centres.max(axis=0)) / (2.0 * cell)) * cell
        while True:
            # The margin covers the rounding of a fragment's position in the shader.
            margin = radii * 1.001 + cell * 0.01
            first = np.floor((centres - margin[:, None] - origin) / cell)
            last = np.floor((centres + margin[:, None] - origin) / cell)
            sizes = last - first + 1.0
            covered = np.prod(sizes, axis=1)
            wide = covered > _MAX_CELLS
            if covered[~wide].sum() <= MAX_ENTRIES or cell >= _FARTHEST:
                break
            cell *= 2.0
            origin = np.floor(origin / cell) * cell
        everywhere = np.sort(np.concatenate([everywhere, index[wide]]))
        narrow = ~wide
        if not narrow.any():
            return cls._empty(everywhere)
        index, centres, margin = index[narrow], centres[narrow], margin[narrow]
        first = first[narrow].astype(np.int64)
        sizes = sizes[narrow].astype(np.int64)
        low = first.min(axis=0)
        high = (first + sizes).max(axis=0) - 1
        bits = _table_bits(high - low + 1)

        # Each light's block of cells, all the blocks one after another.
        volumes = np.prod(sizes, axis=1)
        owner = np.repeat(np.arange(index.size), volumes)
        within = np.arange(int(volumes.sum())) - np.repeat(np.cumsum(volumes) - volumes, volumes)
        width, height = sizes[owner, 0], sizes[owner, 1]
        cells = first[owner] + np.stack(
            [within % width, within // width % height, within // (width * height)], axis=1)
        corner = origin + cells * cell
        nearest = np.clip(centres[owner], corner, corner + cell)
        reached = np.sum((nearest - centres[owner]) ** 2, axis=1) <= margin[owner] ** 2
        cells, owner = cells[reached], owner[reached]

        # One entry for a light in a bucket, however many of its cells share it.
        # Sorted and thinned by hand: np.unique takes several times as long.
        count = len(positions)
        keys = np.sort(_buckets(cells, bits) * count + index[owner])
        keys = keys[np.diff(keys, prepend=-1) != 0]
        buckets, entries = np.divmod(keys, count)
        counts = np.bincount(buckets, minlength=1 << sum(bits))
        return cls(origin, cell, low, high, bits, everywhere,
                   np.cumsum(counts) - counts, counts, entries)

    @classmethod
    def _empty(cls, everywhere: np.ndarray) -> LightGrid:
        """A grid with no cells, for lights that are each given to every point or none"""
        nothing = np.zeros(1, dtype=np.int64)
        return cls(np.zeros(3), 1.0, np.zeros(3, np.int64), np.full(3, -1, np.int64), (0, 0, 0),
                   everywhere, nothing, nothing, nothing[:0])

    def lights_at(self, point: Any) -> np.ndarray:
        """The indices of the lights the shader loops over at world `point`, in its order"""
        place = (np.asarray(point, dtype=np.float64) - self.origin) / self.cell
        cell = np.floor(place)
        if not (np.all(cell >= self.low) and np.all(cell <= self.high)):
            return self.everywhere
        bucket = int(_buckets(cell.astype(np.int64)[None], self.bits)[0])
        first = self.firsts[bucket]
        return np.concatenate([self.everywhere, self.entries[first:first + self.counts[bucket]]])


def _table_bits(extent: np.ndarray) -> tuple[int, int, int]:
    """Bits of the bucket index for each axis of a grid `extent` cells across"""
    bits = [max(0, int(math.ceil(math.log2(int(size))))) for size in extent]
    while sum(bits) > MAX_GRID_BITS:
        bits[bits.index(max(bits))] -= 1
    return bits[0], bits[1], bits[2]


def _buckets(cells: np.ndarray, bits: tuple[int, int, int]) -> np.ndarray:
    """The bucket of each (N, 3) cell: its coordinates modulo the table, x lowest"""
    x, y, z = (cells[:, axis] & ((1 << bits[axis]) - 1) for axis in range(3))
    return cast('np.ndarray', x | y << bits[0] | z << (bits[0] + bits[1]))


@dataclass(frozen=True)
class PackedLights:
    """A grid and its lights' records as the RGBA32F texels the shader reads

    The records come first, :data:`RECORD_TEXELS` each. `everywhere`,
    `headers` and `lists` are the texels their parts start at: four light
    indices a texel, two (first, count) headers a texel, and four indices a
    texel.
    """

    texels: np.ndarray
    everywhere: int
    headers: int
    lists: int


def pack(grid: LightGrid, positions: Any, reaches: Any, records: np.ndarray) -> PackedLights:
    """`grid` and `records`, (N, RECORD_TEXELS, 4), as one array of texels

    The first texel of each record is written here: the light's position
    relative to the grid's origin, which keeps its precision in 32 bits far
    from the world's, and its reach, 0 where it has none.
    """
    positions = np.asarray(positions, dtype=np.float64).reshape(-1, 3)
    reaches = np.asarray(reaches, dtype=np.float64).reshape(-1)
    held = np.array(records, dtype=np.float32).reshape(-1, RECORD_TEXELS, 4)
    held[:, 0, :3] = np.nan_to_num(positions - grid.origin, posinf=_FARTHEST, neginf=-_FARTHEST)
    # A reach of nothing is written as nearly nothing, 0 being no limit.
    held[:, 0, 3] = np.where(reaches < _FARTHEST, np.maximum(reaches, 1e-6), 0.0)
    headers = np.stack([grid.firsts, grid.counts], axis=1)
    parts = [held.reshape(-1, 4), _texels(grid.everywhere), _texels(headers),
             _texels(grid.entries)]
    starts = np.cumsum([len(part) for part in parts])
    return PackedLights(np.concatenate(parts), int(starts[0]), int(starts[1]), int(starts[2]))


def _texels(values: np.ndarray) -> np.ndarray:
    """`values`, whole numbers below 2 ** 24, four to an RGBA32F texel"""
    flat = np.asarray(values, dtype=np.float32).reshape(-1)
    texels = np.zeros((-(-flat.size // 4), 4), dtype=np.float32)
    texels.reshape(-1)[:flat.size] = flat
    return texels
