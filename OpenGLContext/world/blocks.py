"""City blocks of facade buildings, one block to a tile: the content of a tile of a city.

A tile holds one block of buildings round a courtyard, with half a street along each of its edges.  :func:`plan_tile` places the buildings
(a function of the seed and the tile's key alone, so the same tile is the same wherever and whenever it is made), and :class:`BlockAuthor`
builds them with :class:`~OpenGLContext.scenegraph.facade.FacadeKit`: walls with window openings, reveals, sills, frames and a lit room
behind each lit window, slabs, balconies and fire escapes, roofs with plant.  The pieces of every building are gathered by role, so a tile
is a dozen shapes in all (:data:`ROLES` and one wall for each look of building) however many buildings it holds.

``levels`` of 2 builds the tile twice, once with every detail (``detail`` 2 of the facade kit) and once as flat walls with a picture of the
room in each opening (``detail`` 0), and the tile is then a :class:`~OpenGLContext.scenegraph.lod.ScreenCoverageLOD` that draws the second
beyond ``handover`` metres from the tile's middle.

The author is the pair :class:`~OpenGLContext.world.tiles.GridTiles` takes: :meth:`BlockAuthor.make` returns arrays and runs in a child
process or a worker thread, and :meth:`BlockAuthor.assemble` makes the nodes from them.
"""
from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np

from OpenGLContext.scenegraph import basenodes, lod, surfaces
from OpenGLContext.scenegraph.facade import FacadeKit, Face, WindowStyle
from OpenGLContext.scenegraph.interiors import RoomAtlas
from OpenGLContext.scenegraph.surfaces import Geometry
from OpenGLContext.world.grid import TileGrid, TileKey
from OpenGLContext.world.tiles import TileContent, static_shape

__all__ = ['Building', 'BlockAuthor', 'BlockMaker', 'plan_tile', 'ROLES_WITHOUT_WALL']

#: The roles of a facade kit other than its wall, each a shape of its own material.
ROLES_WITHOUT_WALL: tuple[str, ...] = ('slab', 'reveal', 'frame', 'glass', 'room', 'roof', 'plant', 'metal')
#: The storey height of a look, where it is not the default 3.4 m.
_FLOOR_HEIGHT = {'glazed': 3.7, 'warehouse': 4.2}
#: The room atlas's layout: columns, rows and the pixels of a cell.
ATLAS = (8, 6, 48)
_PLAIN = ('ground', 'pad')


@dataclass(frozen=True)
class Building:
    """One building of a block: where its middle is in the tile (x, z from the tile's middle), its footprint, the way its front faces
    (``yaw`` radians, 0 facing +z), its storeys and the name of its look."""

    x: float
    z: float
    width: float
    depth: float
    yaw: float
    floors: int
    look: str
    seed: int


def plan_tile(key: TileKey, seed: int, edge: float, street: float, depth: float = 16.0, floors: tuple[int, int] = (3, 9)) -> list[Building]:
    """The buildings of the tile ``key``: a ring of them round a courtyard, each facing the street on its side.

    ``edge`` is the tile's width, ``street`` the width of the street along the tile's edges (half of it is inside the tile) and ``depth`` how
    deep the buildings are.  ``floors`` is the lowest and highest number of storeys.  The plan is a function of ``seed`` and ``key``.
    """
    from OpenGLContext.bin.showcase.skyline import BLOCK_LOOKS  # noqa: PLC0415 the looks of a block are the showcase's until the world owns them

    rng = np.random.default_rng([seed, key[0] & 0xFFFFFFFF, key[1] & 0xFFFFFFFF])
    half = (edge - street) / 2.0
    names = list(BLOCK_LOOKS)
    weights = np.array([BLOCK_LOOKS[name].weight for name in names])
    weights = weights / weights.sum()
    found: list[Building] = []
    # the four sides: the middle of the row of buildings across the side, the way they face, and the length the row runs
    # (the north and south rows run the whole width and the east and west rows fit between them)
    sides = (('x', -half + depth / 2.0, math.pi, 2.0 * half), ('x', half - depth / 2.0, 0.0, 2.0 * half),
             ('z', half - depth / 2.0, math.pi / 2.0, 2.0 * (half - depth)), ('z', -half + depth / 2.0, -math.pi / 2.0, 2.0 * (half - depth)))
    for axis, across, yaw, length in sides:
        along = -length / 2.0
        end = length / 2.0
        while end - along > 6.0:
            width = min(float(rng.uniform(12.0, 26.0)), end - along)
            centre = along + width / 2.0
            x, z = (centre, across) if axis == 'x' else (across, centre)
            name = names[int(rng.choice(len(names), p=weights))]
            found.append(Building(x, z, width, depth, yaw, int(rng.integers(floors[0], floors[1] + 1)), name, int(rng.integers(1, 2 ** 31))))
            along += width
    return found


def _faces(building: Building, floor_height: float) -> list[Face]:
    """The four faces of ``building``, each facing out: front, then the three others turning from it."""
    hw, hd = building.width / 2.0, building.depth / 2.0
    corners = [((-hw, hd), (hw, hd)), ((hw, hd), (hw, -hd)), ((hw, -hd), (-hw, -hd)), ((-hw, -hd), (-hw, hd))]
    cos, sin = math.cos(building.yaw), math.sin(building.yaw)

    def turned(point: tuple[float, float]) -> tuple[float, float]:
        return (building.x + point[0] * cos + point[1] * sin, building.z - point[0] * sin + point[1] * cos)
    return [Face(turned(a), turned(b), building.floors, floor_height) for a, b in corners]


def _build(buildings: list[Building], atlas: RoomAtlas, detail: int) -> dict[str, Geometry]:
    """The geometry of ``buildings`` by key: ``'wall:<wall>'`` for each wall material and a role's name for the others."""
    from OpenGLContext.bin.showcase.skyline import BLOCK_LOOKS  # noqa: PLC0415 the looks of a block are the showcase's until the world owns them

    kits: dict[str, FacadeKit] = {}
    for building in buildings:
        look = BLOCK_LOOKS[building.look]
        kit = kits.setdefault(look.wall, FacadeKit(atlas))
        rng = np.random.default_rng(building.seed)
        height = _FLOOR_HEIGHT.get(building.look, 3.4)
        front, *others = _faces(building, height)
        kit.add_face(front, look.windows, rng, detail)
        if detail:
            kit.add_slabs(front, look.windows)
            if look.balconies:
                kit.add_balconies(front, look.windows, rng, look.balconies)
        for face in others:
            kit.add_wall(face, look.windows)
        kit.add_roof((building.x, building.z), (building.width, building.depth), building.floors * height, rng, parapet=1.0, plant=1.0 if detail else 0.5)
    made: dict[str, Geometry] = {}
    parts: dict[str, list[Geometry]] = {}
    for wall, kit in kits.items():
        for role, geometry in kit.geometries().items():
            if role == 'wall':
                made['wall:%s' % wall] = geometry
            else:
                parts.setdefault(role, []).append(geometry)
    for role, geometries in parts.items():
        made[role] = surfaces.merge(geometries) if len(geometries) > 1 else geometries[0]
    return made


class BlockMaker:
    """The tile maker a child process builds: ``make(key)`` is a tile's arrays by level and key.

    ``seed`` varies the city, ``edge`` and ``street`` are the tile's width and the width of the street along its edges, ``levels`` is how many
    levels of detail a tile is built at (1 or 2), ``floors`` the lowest and highest storey count.
    """

    def __init__(self, seed: int = 1, edge: float = 128.0, street: float = 14.0, levels: int = 1, floors: tuple[int, int] = (3, 9)) -> None:
        if levels not in (1, 2):
            raise ValueError('a tile has one or two levels, not %r' % (levels,))
        self.seed, self.edge, self.street, self.levels, self.floors = seed, float(edge), float(street), levels, (int(floors[0]), int(floors[1]))
        self.atlas = RoomAtlas(*ATLAS)

    def make(self, key: TileKey) -> list[dict[str, tuple[np.ndarray, ...]]]:
        """The arrays (positions, normals, texcoords, tangents, indices) of each level of tile ``key``, finest first."""
        buildings = plan_tile(key, self.seed, self.edge, self.street, floors=self.floors)
        inner = (self.edge - self.street) / 2.0
        ground = surfaces.moved(surfaces.block((self.edge, 0.3, self.edge), repeat=16.0), (0.0, -0.3, 0.0))
        pad = surfaces.moved(surfaces.block((2.0 * inner, 0.3, 2.0 * inner), repeat=8.0), (0.0, -0.1, 0.0))
        levels = []
        for detail in (2, 0)[:self.levels]:
            built = _build(buildings, self.atlas, detail)
            built['ground'], built['pad'] = ground, pad
            levels.append({name: tuple(geometry) for name, geometry in built.items()})
        return levels


def _geometry(arrays: tuple[np.ndarray, ...]) -> Geometry:
    return Geometry(*arrays)


class BlockAuthor:
    """A tile author for :class:`~OpenGLContext.world.tiles.GridTiles`: the blocks of :class:`BlockMaker` as nodes.

    ``materials`` names a material for each role of a facade kit (:data:`ROLES_WITHOUT_WALL`), for each wall (``'brick'``, ``'brick_dark'``,
    ``'concrete'``, ``'render'``, ``'curtain'`` as the showcase names them) and for ``'ground'`` and ``'pad'``.  A tile of two levels is a
    ``ScreenCoverageLOD`` that hands over at ``handover`` metres, as seen through a lens of ``field_of_view`` degrees.
    """

    def __init__(self, grid: TileGrid, materials: Mapping[str, Any], maker: BlockMaker, *, handover: float = 160.0, field_of_view: float = 45.0) -> None:
        self.grid = grid
        self.materials = materials
        self.maker = maker
        self.handover = float(handover)
        self.field_of_view = field_of_view

    def make(self, key: TileKey) -> Any:
        """The tile's arrays: :meth:`BlockMaker.make`."""
        return self.maker.make(key)

    def assemble(self, key: TileKey, payload: Any) -> tuple[TileContent, int]:
        """The tile's nodes from ``payload``, and its bytes: the arrays of every level."""
        from OpenGLContext.bin.showcase.skyline import WALL_MATERIALS  # noqa: PLC0415 the looks of a block are the showcase's until the world owns them

        groups, shapes, triangles, nbytes = [], 0, 0, 0
        for level in payload:
            children = []
            for name, arrays in level.items():
                geometry = _geometry(arrays)
                if name.startswith('wall:'):
                    material = self.materials[WALL_MATERIALS[name[5:]]]
                else:
                    material = self.materials[name]
                children.append(static_shape(geometry, material, cast_shadow=name not in ('room', 'glass', 'frame', 'reveal')))
                nbytes += sum(array.nbytes for array in arrays)
                triangles += len(geometry.indices) // 3
            shapes += len(children)
            groups.append(basenodes.Group(children=children))
        if len(groups) == 1:
            return TileContent(groups[0], shapes, triangles), nbytes
        radius = self.grid.edge * 0.75
        tangent = lod.viewer_tangent(self.field_of_view)
        near = lod.screen_fraction(radius, self.handover + radius, tangent)
        node = lod.ScreenCoverageLOD(level=groups, screenCoverage=[near, 0.0], center=(0.0, 30.0, 0.0), radius=radius)
        return TileContent(basenodes.Group(children=[node]), shapes, triangles), nbytes
