"""The skyline: towers 300 to 800 metres out with their own lit window grids, neon crowns and aircraft lamps, and lower blocks nearer.

Each tower is a stack of set-back tiers whose four faces read one emissive picture of their windows: floors lit in runs, rooms of
different brightness and fittings, the tint varying from tower to tower (:func:`~OpenGLContext.bin.showcase.textures.tower_windows`), with
floor slabs across the faces and a parapet and plant on every roof.  The blocks between the site and the towers are built as geometry
(:mod:`~OpenGLContext.scenegraph.facade`): walls of brick, concrete, render or curtain glazing with reveals, sills and frames round their windows,
a lit room behind each lit window, balconies, fire escapes, set-backs and roof plant.  A block is built at three levels of detail
(:data:`LEVEL_DETAILS`) and the blocks are gathered into cells of the ground (:class:`~OpenGLContext.scenegraph.cells.CellLevels`), each cell
a :class:`~OpenGLContext.scenegraph.lod.ScreenCoverageLOD` that the render pass culls with the view and draws at the level its distance from
the camera asks for.  The windows' brightness is under the emissive-light threshold, so the buildings are seen and light nothing.
The same ``seed`` makes the same skyline.  No GL.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np

from OpenGLContext.bin.showcase import build, textures
from OpenGLContext.bin.showcase.materials import DRY, emissive
from OpenGLContext.scenegraph import interiors, surfaces
from OpenGLContext.scenegraph.cells import CellLevels
from OpenGLContext.scenegraph.facade import FacadeKit, Face, WindowStyle, replay
from OpenGLContext.scenegraph.surfaces import Geometry

__all__ = ['BLOCK_LOOKS', 'LEVEL_DETAILS', 'WALL_MATERIALS', 'BlockLook', 'Tower', 'plan_towers', 'tower_geometry', 'Skyline']

#: Neon colours a tower's crown or edges may take, linear.
CROWNS = ((0.1, 0.9, 0.5), (0.1, 0.75, 1.0), (1.0, 0.1, 0.55), (1.0, 0.45, 0.1), (0.7, 0.3, 1.0))


@dataclass(frozen=True)
class BlockLook:
    """How a kind of block is faced: the wall material by name, the length its texture repeats over, the layout of its windows, the share of its
    windows with a balcony and whether a fire escape may climb it."""

    wall: str
    tile: float
    windows: WindowStyle
    balconies: float = 0.0
    escape: bool = False
    weight: float = 1.0


#: The kinds of block, by name.  A block takes one with the probability of its ``weight``.
BLOCK_LOOKS: dict[str, BlockLook] = {
    'tenement': BlockLook('brick', 1.6, WindowStyle(pitch=3.6, width=1.6, height=1.7, sill=0.9, narrow=0.3, blank=0.05, lit_floors=0.75, lit=0.9, dim=0.18), 0.2, True, 2.0),
    'warehouse': BlockLook('brick_dark', 1.6, WindowStyle(pitch=4.4, width=2.4, height=2.2, sill=1.2, reveal=0.3, narrow=0.1, lit_floors=0.55, dim=0.12), 0.0, True, 1.2),
    'office': BlockLook('concrete', 4.0, WindowStyle(pitch=3.0, width=2.3, height=1.9, sill=0.85, reveal=0.16, narrow=0.05, lit_floors=0.8, dim=0.2), 0.0, False, 1.5),
    'flats': BlockLook('render', 4.0, WindowStyle(pitch=3.3, width=1.5, height=1.9, sill=0.7, narrow=0.25, lit_floors=0.7, dim=0.2), 0.35, False, 1.5),
    'glazed': BlockLook('curtain', 4.0, WindowStyle(pitch=2.4, width=2.22, height=2.35, sill=0.85, reveal=0.1, narrow=0.0, frame=0.05, lit_floors=0.75, dim=0.2), 0.0, False, 1.0),
}
#: The facade detail (:meth:`~OpenGLContext.scenegraph.facade.FacadeKit.add_face`) of each level of a block's chain, finest first: rooms behind the windows
#: with frames and reveals, a back wall behind each lit window, and one wall with a quad for each window in front of it.
LEVEL_DETAILS: tuple[int, ...] = (2, 1, -1)
#: The material of each wall look in :class:`~OpenGLContext.bin.showcase.materials.Materials`.
WALL_MATERIALS: dict[str, str] = {'brick': 'brick', 'brick_dark': 'brick_dark', 'concrete': 'concrete_wall', 'render': 'render_warm', 'curtain': 'spandrel_glass'}
#: Storey heights, by the look.
_FLOOR_HEIGHT = {'glazed': 3.7, 'warehouse': 4.2}


@dataclass(frozen=True)
class Tower:
    """One tower: where it stands (x, z), its footprint, height, the number of window columns and floors, and its crown colour, if any."""

    x: float
    z: float
    width: float
    depth: float
    height: float
    columns: int
    floors: int
    seed: int
    crown: tuple[float, float, float] | None
    tint: int


def plan_towers(seed: int = 2, count: int = 14, near: float = 300.0, far: float = 800.0, *, forward: float = 0.0, spread: float = math.radians(150)) -> list[Tower]:
    """``count`` towers on arcs between ``near`` and ``far`` metres from the origin: most within ``spread`` radians either side of ``forward``
    (the direction of -z turned by ``forward``), the rest anywhere round.  Heights run 120 to 330 m and are never a tower's width under 2."""
    rng = np.random.default_rng(seed)
    towers: list[Tower] = []
    for i in range(count):
        bearing = forward + (rng.random() - 0.5) * 2.0 * (spread if i < int(count * 0.75) else math.pi)
        distance = near + (far - near) * rng.random() ** 1.3
        width = 30.0 + 40.0 * rng.random()
        depth = 28.0 + 36.0 * rng.random()
        height = 120.0 + 210.0 * rng.random() ** 1.4
        columns = max(4, int(width / 3.6))
        floors = int(height / 4.0)
        towers.append(Tower(math.sin(bearing) * distance, -math.cos(bearing) * distance, width, depth, height, columns, floors,
                            int(rng.integers(1, 10 ** 6)), CROWNS[int(rng.integers(len(CROWNS)))] if rng.random() < 0.55 else None,
                            int(rng.integers(0, 3))))
    return towers


def tower_geometry(tower: Tower) -> tuple[Geometry, Geometry]:
    """``(sides, roof)`` of ``tower``: the four faces whose texture coordinates run 0 to 1 across each (row 0 at the top), and the roof."""
    hw, hd, h = tower.width / 2.0, tower.depth / 2.0, tower.height
    corners = [(-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd)]
    normals = [(0, 0, -1), (1, 0, 0), (0, 0, 1), (-1, 0, 0)]
    positions: list[list[float]] = []
    norms: list[tuple[int, int, int]] = []
    uvs: list[list[int]] = []
    tangents: list[list[float]] = []
    indices: list[int] = []
    for i in range(4):
        (ax, az), (bx, bz) = corners[i], corners[(i + 1) % 4]
        base = len(positions)
        positions += [[ax, 0, az], [bx, 0, bz], [bx, h, bz], [ax, h, az]]
        norms += [normals[i]] * 4
        uvs += [[0, 1], [1, 1], [1, 0], [0, 0]]
        d = np.array([bx - ax, 0.0, bz - az])
        d /= np.linalg.norm(d)
        tangents += [[d[0], 0, d[2], 1]] * 4
        indices += [base, base + 2, base + 1, base, base + 3, base + 2]
    sides = Geometry(np.asarray(positions, 'f'), np.asarray(norms, 'f'), np.asarray(uvs, 'f'), np.asarray(tangents, 'f'), np.asarray(indices, np.uint32))
    roof = surfaces.moved(surfaces.block((tower.width, 1.5, tower.depth)), (0, h + 0.75, 0))
    return sides, roof


class Skyline:
    """The nodes of the towers, the blocks and their lamps.

    ``detail`` scales the resolution of the generated maps.  ``midrise`` False leaves out the row of mid-rise buildings behind the station.
    :attr:`cells` holds the blocks' geometry by cell, level and role, and :attr:`chains` is the :class:`~OpenGLContext.scenegraph.lod.ScreenCoverageLOD`
    of each cell, which are also in :attr:`nodes`.  The ray scene holds the blocks at their flat level, in a :class:`~OpenGLContext.scenegraph.rayproxy.RayProxy`
    in :attr:`nodes`, and not the chains.
    """

    #: The distances in metres from the camera to the middle of a cell at which the cell is drawn a level coarser than the one before:
    #: the levels of :data:`LEVEL_DETAILS` hand over at these.
    HANDOVER = (140.0, 230.0)
    #: The side in metres of the squares of the ground the blocks are gathered into.
    CELL = 40.0
    #: A block within this many metres of the site takes the draws of its balconies and fire escapes from the seed's stream, and one beyond it has plain
    #: walls on the faces that look away from the camera paths.  The seed makes the same blocks and windows.
    SITE_RANGE = 230.0

    def __init__(self, materials: Any, detail: float = 1.0, seed: int = 2, count: int = 14, midrise: bool = True) -> None:
        self.m = materials
        self.towers = plan_towers(seed, count)
        self.nodes: list[Any] = []
        self.cells = CellLevels(self.CELL, len(LEVEL_DETAILS))
        self.chains: list[Any] = []
        self._kits: dict[tuple[str, tuple[int, int], int], FacadeKit] = {}
        self._trim: list[dict[str, Geometry]] = []
        picture, self.atlas = interiors.room_atlas(8, 6, 48 if detail >= 1.0 else 24, seed)
        self._rooms_picture = picture
        self._build(seed, detail)
        self._district(seed, detail, midrise=midrise)
        self._emit_facades()

    # -- towers --------------------------------------------------------------------------
    def _window_material(self, tower: Tower, detail: float) -> Any:
        from PIL import Image

        from OpenGLContext.scenegraph.imagedata import ImageDataTexture

        palettes = (((1.0, 0.78, 0.45), (1.0, 0.88, 0.7), (0.75, 0.85, 1.0)), ((1.0, 0.7, 0.4), (0.95, 0.95, 0.85), (1.0, 0.55, 0.3)),
                    ((0.8, 0.9, 1.0), (0.9, 0.95, 1.0), (1.0, 0.85, 0.6)))
        scale = max(4, int(round(12 * math.sqrt(detail))))
        picture = textures.tower_windows(tower.columns, tower.floors, tower.seed, size=(tower.columns * scale, tower.floors * scale),
                                         lit=0.4 + 0.2 * (tower.tint / 2.0), palette=palettes[tower.tint])
        maps = textures.facade(tower.columns, tower.floors, scale, tower.seed)
        return surfaces.pbr_material(maps, relief=1.0, roughness=1.0, metallic=1.0, emissiveColor=(1.0, 1.0, 1.0), emissiveStrength=2.4,
                                     emissiveTexture=ImageDataTexture(image=Image.fromarray(picture, 'RGB')), **DRY)

    @staticmethod
    def tiers(tower: Tower) -> list[Tower]:
        """``tower`` as set-back tiers: a tall one is three, a shorter one two, each narrower than the one below and with its own windows."""
        shape = ((1.0, 1.0, 0.0, 0.64), (0.76, 0.8, 0.64, 0.88), (0.52, 0.58, 0.88, 1.0)) if tower.height > 200 else ((1.0, 1.0, 0.0, 0.8), (0.7, 0.75, 0.8, 1.0))
        found = []
        for number, (wide, deep, low, high) in enumerate(shape):
            height = tower.height * (high - low)
            width, depth = tower.width * wide, tower.depth * deep
            found.append(Tower(tower.x, tower.z, width, depth, height, max(3, int(width / 3.4)), max(2, int(height / 4.0)), tower.seed + number,
                               tower.crown if number == len(shape) - 1 else None, tower.tint))
        return found

    def _kit(self, wall: str, cell: tuple[int, int], level: int) -> FacadeKit:
        """The kit of the blocks of one wall look in one cell at one level."""
        key = (wall, cell, level)
        if key not in self._kits:
            self._kits[key] = FacadeKit(self.atlas)
        return self._kits[key]

    def _build(self, seed: int, detail: float) -> None:
        rooftop = self.m['steel_dark']
        crown_kit = build.Kit()
        lamp = self.m.add('aircraft', emissive((1.0, 0.03, 0.02), 2.8))
        rng = np.random.default_rng(seed + 7)
        slab_style = WindowStyle(tile=4.0, slab=0.3, slab_out=0.1)
        for tower in self.towers:
            base = 0.0
            tiers = self.tiers(tower)
            trim = FacadeKit(self.atlas)
            for number, tier in enumerate(tiers):
                sides, _roof = tower_geometry(tier)
                self.nodes.append(build.static_shape(surfaces.moved(sides, (tier.x, base, tier.z)), self._window_material(tier, detail)))
                roof_y = base + tier.height
                trim.add_roof((tier.x, tier.z), (tier.width, tier.depth), roof_y, rng, parapet=1.2, plant=0.0 if number < len(tiers) - 1 else 1.5)
                for face in self._faces(tier.x, tier.z, tier.width, tier.depth, 0.0, tier.floors, 4.0, base):
                    trim.add_slabs(face, slab_style, every=2)
                if number < len(tiers) - 1:
                    # a ledge where the next tier sets back
                    crown_kit.add(self.m['alu'], surfaces.moved(surfaces.block((tier.width + 1.0, 0.5, tier.depth + 1.0)), (tier.x, base + tier.height + 1.6, tier.z)))
                base += tier.height
            self._trim.append(trim.geometries())
            top = tiers[-1]
            height = base
            # plant on the roof, an antenna and aircraft lamps on its corners
            crown_kit.add(rooftop, surfaces.moved(surfaces.block((top.width * 0.5, 6.0, top.depth * 0.5)), (tower.x, height + 4.5, tower.z)))
            crown_kit.add(rooftop, surfaces.moved(surfaces.block((top.width * 0.2, 3.0, top.depth * 0.25)), (tower.x + top.width * 0.2, height + 9.0, tower.z)))
            crown_kit.add(rooftop, build.tube((tower.x, height + 7.5, tower.z), (tower.x, height + 46.0, tower.z), 0.5, 6))
            for sx in (-1, 1):
                for sz in (-1, 1):
                    crown_kit.add(lamp, surfaces.moved(surfaces.sphere(1.3, 8), (tower.x + sx * top.width / 2.0, height + 2.0, tower.z + sz * top.depth / 2.0)))
            crown_kit.add(lamp, surfaces.moved(surfaces.sphere(1.6, 8), (tower.x, height + 46.0, tower.z)))
            if tower.crown is not None:
                neon = self.m.add('crown%d' % tower.seed, emissive(tower.crown, 2.8))
                for sx in (-1, 1):
                    for sz in (-1, 1):
                        crown_kit.add(neon, surfaces.moved(surfaces.block((0.9, height * 0.9, 0.9)),
                                                           (tower.x + sx * (tower.width / 2.0 + 0.3), height * 0.45, tower.z + sz * (tower.depth / 2.0 + 0.3))))
                crown_kit.add(neon, surfaces.moved(surfaces.block((top.width + 1.2, 2.0, top.depth + 1.2)), (tower.x, height - 1.0, tower.z)))
            index = self.towers.index(tower)
            if index % 3 == 2:
                # a hip roof on the top tier, with a lit band under its eaves
                crown_kit.add(self.m['alu'], build.pyramid(top.width * 0.9, top.depth * 0.9, top.width * 0.35, (tower.x, height + 0.4, tower.z)))
                band = self.m.add('band%d' % index, emissive((1.0, 0.55, 0.2) if index % 2 else (0.3, 0.8, 1.0), 2.8))
                crown_kit.add(band, surfaces.moved(surfaces.block((top.width + 0.6, 1.2, top.depth + 0.6)), (tower.x, height - 2.2, tower.z)))
            if index % 5 == 3:
                # a lit banner across the face toward the site
                banner = self.m.add('banner%d' % index, emissive((1.0, 0.8, 0.3), 2.8))
                crown_kit.add(banner, surfaces.moved(surfaces.block((tiers[0].width * 0.6, 4.0, 0.6)), (tower.x, tiers[0].height * 0.8, tower.z + tiers[0].depth / 2.0 + 0.4)))
            if index % 4 == 0:
                # a helipad: a ring of light on the roof of the top tier
                crown_kit.add(self.m.add('helipad', emissive((0.2, 0.9, 1.0), 2.8)), surfaces.moved(surfaces.placed(build.ring(top.width * 0.3, top.width * 0.33, 48), (0, 0, 0), (1.0, 0.0, 0.0, -math.pi / 2)),
                                                                                                    (tower.x, height + 0.2, tower.z)))
            if index % 5 == 1:
                # a lit vertical sign down a corner of the face toward the site
                sign = self.m.add('towersign%d' % index, emissive((1.0, 0.1, 0.55) if index % 2 else (0.1, 0.8, 1.0), 2.8))
                crown_kit.add(sign, surfaces.moved(surfaces.block((3.0, tiers[0].height * 0.55, 0.8)), (tower.x + tower.width * 0.25, tiers[0].height * 0.55, tower.z + tower.depth / 2.0 + 0.5)))
        self.nodes += crown_kit.shapes()

    # -- blocks ------------------------------------------------------------------------------
    @staticmethod
    def _faces(x: float, z: float, width: float, depth: float, yaw: float, floors: int, floor_height: float, base: float) -> list[Face]:
        """The four faces of the box of ``width`` (x) by ``depth`` (z) at ``x, z`` turned ``yaw`` about its middle, each facing out: front (+z), +x, back, -x."""
        hw, hd = width / 2.0, depth / 2.0
        corners = [((-hw, hd), (hw, hd)), ((hw, hd), (hw, -hd)), ((hw, -hd), (-hw, -hd)), ((-hw, -hd), (-hw, hd))]
        cos, sin = math.cos(yaw), math.sin(yaw)

        def turned(point: tuple[float, float]) -> tuple[float, float]:
            return (x + point[0] * cos + point[1] * sin, z - point[0] * sin + point[1] * cos)
        return [Face(turned(a), turned(b), floors, floor_height, base) for a, b in corners]

    def _choose_look(self, rng: np.random.Generator) -> tuple[str, BlockLook]:
        names = list(BLOCK_LOOKS)
        weights = np.array([BLOCK_LOOKS[name].weight for name in names])
        name = names[int(rng.choice(len(names), p=weights / weights.sum()))]
        return name, BLOCK_LOOKS[name]

    def _near_site(self, x: float, z: float) -> bool:
        """Whether ``x, z`` is within :attr:`SITE_RANGE` metres of the site."""
        return math.hypot(x, z) < self.SITE_RANGE

    def add_block(self, rng: np.random.Generator, x: float, z: float, width: float, depth: float, floors: int, *, yaw: float = 0.0,
                  look: tuple[str, BlockLook] | None = None, shops: bool = False, toward: tuple[float, float] = (0.0, 0.0)) -> None:
        """A block at ``x, z`` at every level of :data:`LEVEL_DETAILS`, in the cell of the ground it stands in: its faces, the set-back of a tall one,
        balconies and fire escapes by its look, and the plant on its roof.

        ``shops`` makes the lowest storey of the face toward ``+z`` glazed shopfronts.  ``toward`` is where the camera paths are: a face that
        looks away from it is built flat, and a plain wall in a block beyond :attr:`SITE_RANGE`.  The levels take the same draws, so a window
        lit at one level is lit at the others, and ``rng`` ends where it would after a build at one level.
        """
        name, kind = look if look is not None else self._choose_look(rng)
        near = self._near_site(x, z)
        cell = self.cells.cell_of(x, z)
        # Balconies and fire escapes of a block the stream builds none for are drawn from a stream of their own, so that they are there at the finest levels.
        extra = int(rng.bit_generator.state['state']['state'] % (1 << 62))
        for level, each in enumerate(replay(rng, len(LEVEL_DETAILS))):
            self._build_block(each, np.random.default_rng(extra), self._kit(kind.wall, cell, level), LEVEL_DETAILS[level], near, name, kind,
                              (x, z, width, depth, floors, yaw), shops, toward)

    def _build_block(self, rng: np.random.Generator, extra: np.random.Generator, kit: FacadeKit, detail: int, near: bool, name: str, kind: BlockLook,
                     plan: tuple[float, float, float, float, int, float], shops: bool, toward: tuple[float, float]) -> None:
        """One block at one level: ``detail`` is how much of it is built, and ``near`` whether its balconies and fire escapes take their draws from ``rng`` or from ``extra``."""
        x, z, width, depth, floors, yaw = plan
        style = kind.windows
        fh = _FLOOR_HEIGHT.get(name, 3.4)
        tiers = [(width, depth, floors)]
        if floors >= 7:
            tiers = [(width, depth, int(floors * 0.6)), (width * 0.72, depth * 0.78, floors - int(floors * 0.6))]
        drawn = rng if near else extra
        # what is built only near goes to a kit that is thrown away at a level too far for it, its draws taken all the same
        decor = kit if detail >= 1 else FacadeKit(self.atlas)
        base = 0.0
        for number, (w, d, n) in enumerate(tiers):
            faces = self._faces(x, z, w, d, yaw, n, fh, base)
            for index, face in enumerate(faces):
                away = float(np.dot(face.outward, (toward[0] - x, 0.0, toward[1] - z))) < -0.3 * max(math.hypot(toward[0] - x, toward[1] - z), 1.0)
                if away and not near:
                    kit.add_wall(face, style)
                    continue
                if shops and number == 0 and index == 0:
                    self._shopfront(rng, kit, face, style, detail)
                else:
                    kit.add_face(face, style, rng, min(detail, 0) if away else detail)
                    kit.add_slabs(face, style, front_only=detail < 0)
                    if kind.balconies and number == 0 and index % 2 == 0:
                        decor.add_balconies(face, style, drawn, kind.balconies)
            if kind.escape and number == 0 and drawn.random() < 0.5 and n >= 2:
                side = faces[int(drawn.choice([1, 3]))]
                decor.add_fire_escape(side, side.width * (0.3 + 0.4 * drawn.random()), style)
            top = base + n * fh
            kit.add_roof((x, z), (w, d), top, rng, parapet=1.0, plant=1.0 if number == len(tiers) - 1 else 0.0, detail=detail)
            base = top

    def _shopfront(self, rng: np.random.Generator, kit: FacadeKit, face: Face, style: WindowStyle, detail: int) -> None:
        """The face with a glazed, lit storey of shops under the block's own windows."""
        shops = WindowStyle(pitch=4.2, width=3.6, height=2.6, sill=0.35, reveal=0.3, lit=0.95, lit_floors=1.0, narrow=0.0, frame=0.08, tile=style.tile, slab=0.4)
        ground = Face(face.a, face.b, 1, 4.2, face.base)
        kit.add_face(ground, shops, rng, detail)
        upper = Face(face.a, face.b, max(face.floors - 1, 1), face.floor_height, face.base + 4.2)
        kit.add_face(upper, style, rng, detail)
        kit.add_slabs(upper, style, front_only=detail < 0)
        kit.add_slabs(ground, shops, front_only=detail < 0)

    def _district(self, seed: int, detail: float, count: int = 150, midrise: bool = True) -> None:
        """Blocks between the site and the towers, 70 to 330 m out, from two storeys to ten, each of a kind with its own walls and windows; a row of
        mid-rise buildings with lit shopfronts behind the station."""
        rng = np.random.default_rng(seed + 100)
        shopfronts = build.Kit()
        tanks = build.Kit()
        # a row of mid-rise buildings behind the station, with lit shopfronts at street level, so the skyline stands behind a town
        glows = [self.m.add('shop%d' % n, emissive(colour, 2.8)) for n, colour in enumerate(((1.0, 0.7, 0.4), (0.2, 0.8, 1.0), (1.0, 0.2, 0.6), (1.0, 0.9, 0.7)))]
        x = -92.0 if midrise else 92.0
        while x < 92.0:
            width = float(rng.choice((14.0, 16.0, 20.0)))
            floors = int(rng.choice((4, 5, 6, 7)))
            self.add_block(rng, x + width / 2.0, -92.0, width, 16.0, floors, shops=True, toward=(0.0, 40.0))
            front = -92.0 + 8.05
            for k in range(int(width // 4.2)):
                shopfronts.add(glows[int(rng.integers(len(glows)))], surfaces.moved(surfaces.block((3.2, 0.5, 0.12)), (x + 2.4 + 4.2 * k, 4.6, front + 0.1)))
            x += width + float(rng.uniform(1.0, 4.0))
        placed = 0
        while placed < count:
            angle = rng.random() * 2.0 * math.pi
            distance = 130.0 + 220.0 * rng.random()
            x, z = math.sin(angle) * distance, -math.cos(angle) * distance
            if abs(x) < 105.0 and -42.0 < z < 46.0:
                continue
            self.add_block(rng, x, z, float(rng.choice((14.0, 20.0, 28.0))), float(rng.choice((14.0, 22.0))), int(rng.choice((2, 3, 4, 5, 6, 8, 10))),
                           yaw=float(rng.choice((0.0, 0.0, 0.35, -0.3, 0.7))), toward=(0.0, 20.0))
            placed += 1
        self.nodes += tanks.shapes() + shopfronts.shapes()

    def _materials(self) -> dict[str, Any]:
        """The material of each role of a facade kit, made once: the wall's is chosen by the kit's look."""
        from PIL import Image

        from OpenGLContext.scenegraph.imagedata import ImageDataTexture
        from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial

        m = self.m
        rooms = PhysicalMaterial(baseColor=(0.02, 0.02, 0.02), metallic=0.0, roughness=0.5, emissiveColor=(1.0, 1.0, 1.0), emissiveStrength=2.7,
                                 emissiveTexture=ImageDataTexture(image=Image.fromarray(self._rooms_picture, 'RGB')), **DRY)
        return {'slab': m['kerb'], 'reveal': m['footing'], 'frame': m['steel_dark'], 'glass': m['facade_glass'], 'room': rooms, 'roof': m['canopy_roof'],
                'plant': m['steel_grey'], 'metal': m['steel_dark']}

    def _emit_facades(self) -> None:
        """The cells' chains, and the shapes of each tower's trim.

        A shape is made for each look's wall and one for every other role across the looks, in each cell at each level.
        """
        roles = self._materials()
        for (wall, cell, level), kit in self._kits.items():
            for role, geometry in kit.geometries().items():
                self.cells.add(cell, level, 'wall:' + wall if role == 'wall' else role, geometry)

        def shape_of(key: Any, geometry: Geometry, casts: bool = True) -> Any:
            role = str(key)
            if role.startswith('wall:'):
                return build.static_shape(geometry, self.m[WALL_MATERIALS[role[5:]]])
            return build.static_shape(geometry, roles[role], cast_shadow=casts and role in ('roof', 'plant', 'metal'))

        # the chains draw and cast nothing into the ray scene: the proxy casts what the roofs and plant cast, as the shapes of the levels did
        self.chains = self.cells.nodes(lambda key, geometry: shape_of(key, geometry, casts=False), self.HANDOVER, in_rays=False, from_centre=True)
        self.nodes += self.chains
        self.nodes.append(self.cells.ray_proxy(shape_of))
        for parts in self._trim:
            for role, geometry in parts.items():
                if role == 'wall':
                    self.nodes.append(build.static_shape(geometry, self.m[WALL_MATERIALS['concrete']]))
                else:
                    self.nodes.append(build.static_shape(geometry, roles[role], cast_shadow=role in ('roof', 'plant', 'metal')))
