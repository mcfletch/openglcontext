"""The daytime buildings of the bridge scene: rows of blocks that line the street and the canal, mid-rise blocks beyond them and towers on the skyline.

A block is a box whose walls wear one bay of a facade (:func:`~OpenGLContext.bin.showcase.bridgemap.bay_tile`) repeated by the metre, so a floor
is a whole number of bays high and a wall a whole number across.  Windows are glass that reflects the sky; nothing glows.  The same
``seed`` plans the same buildings.  No GL.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np

from OpenGLContext.bin.showcase import bridgedecals, bridgefacade, bridgemap, bridgeplan, build
from OpenGLContext.bin.showcase.assets import kit as assetkit
from OpenGLContext.scenegraph import surfaces
from OpenGLContext.scenegraph.imagedata import ImageDataTexture
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.scenegraph.surfaces import Geometry

__all__ = ['Block', 'DayTown', 'block_geometry', 'plan_row', 'plan_towers', 'wall']

#: The kinds of facade, with the share of near rows that each takes.
KINDS = ('brick', 'plaster', 'concrete', 'curtain')
_FLOOR = {'curtain': 3.6, 'concrete': 3.4, 'brick': 3.2, 'plaster': 3.2}


@dataclass(frozen=True)
class Block:
    """One building: the middle of its footprint (x, z), the footprint's width along x and depth along z, its floors, its facade kind and the variant of that kind's maps."""

    x: float
    z: float
    width: float
    depth: float
    floors: int
    kind: str
    variant: int = 0
    style: str = ''

    @property
    def height(self) -> float:
        """The height of the walls: whole floors of the storey height of the block's facade style, or of its kind where it has none."""
        return self.floors * (bridgefacade.STYLES[self.style].floor if self.style else _FLOOR[self.kind])


def plan_row(seed: int, front: float, away: float, x_from: float, x_to: float, *, gap: float = 0.0, floors: tuple[int, int] = (4, 9),
             widths: tuple[float, float] = (15.0, 30.0), depth: float = 20.0, styles: tuple[str, ...] = ()) -> list[Block]:
    """Blocks standing side by side from ``x_from`` to ``x_to`` with their fronts on the line ``z = front`` and their bodies going ``away`` (+1 toward +z or -1 toward -z).

    A ``gap`` is left clear on either side of x = 0, where the highway passes.  Each block's front is set back by up to 1.5 m, and the facade kinds follow no pattern.
    """
    rng = np.random.default_rng(seed)
    blocks: list[Block] = []
    x = x_from
    while x < x_to:
        if -gap < x < gap:
            x = gap
            continue
        width = max(3.0, round(float(rng.uniform(*widths)) / 3.0) * 3.0)
        if x < -gap < x + width:
            width = -gap - x
            if width < 6.0:
                x = gap
                continue
        kind = KINDS[int(rng.integers(len(KINDS)))]
        style = styles[int(rng.integers(len(styles)))] if styles else ''
        if style:
            kind = {'brick': 'brick', 'render': 'plaster', 'stone': 'brick', 'concrete': 'concrete'}[bridgefacade.STYLES[style].wall]
        set_back = float(rng.uniform(0.0, 1.5))
        deep = depth + float(rng.uniform(-3.0, 6.0))
        blocks.append(Block(x + width / 2.0, front + away * (set_back + deep / 2.0), width, deep, int(rng.integers(floors[0], floors[1] + 1)), kind, int(rng.integers(0, 3)), style))
        x += width + float(rng.uniform(0.0, 0.6))
    return blocks


def plan_towers(seed: int, count: int, near: float = 220.0, far: float = 800.0, *, forward: float = 0.0, spread: float = math.radians(160)) -> list[Block]:
    """``count`` towers on arcs between ``near`` and ``far`` metres from the origin, most within ``spread`` radians either side of the direction ``forward``
    (turned from -z), glass and concrete, 20 to 70 floors."""
    rng = np.random.default_rng(seed)
    towers: list[Block] = []
    for i in range(count):
        bearing = forward + (rng.random() - 0.5) * 2.0 * (spread if i < int(count * 0.75) else math.pi)
        distance = near + (far - near) * rng.random() ** 1.2
        width = float(rng.uniform(30.0, 60.0))
        towers.append(Block(math.sin(bearing) * distance, -math.cos(bearing) * distance, width, float(rng.uniform(28.0, 50.0)), int(rng.integers(20, 71)),
                            'curtain' if rng.random() < 0.7 else 'concrete', int(rng.integers(0, 3))))
    return towers


def wall(a: tuple[float, float], b: tuple[float, float], y0: float, y1: float, bay: tuple[float, float], toward: tuple[float, float]) -> Geometry:
    """A vertical wall from plan point ``a`` to ``b`` between heights ``y0`` and ``y1``, facing the side of the line that ``toward`` is on.

    Texture coordinates count bays: u along the wall from ``a``, v from the top down, so a wall ``y1`` a whole number of floors above its foot ends on a floor line.
    """
    ax, az = a
    bx, bz = b
    dx, dz = bx - ax, bz - az
    length = math.hypot(dx, dz)
    normal = (-dz / length, 0.0, dx / length)
    mid = ((ax + bx) / 2.0, (az + bz) / 2.0)
    if normal[0] * (toward[0] - mid[0]) + normal[2] * (toward[1] - mid[1]) < 0.0:
        ax, az, bx, bz = bx, bz, ax, az
        dx, dz = -dx, -dz
        normal = (-dz / length, 0.0, dx / length)
    positions = np.array([[ax, y0, az], [bx, y0, bz], [bx, y1, bz], [ax, y1, az]], 'f')
    u = length / bay[0]
    top = (y1 - y0) / bay[1]
    texcoords = np.array([[0.0, top], [u, top], [u, 0.0], [0.0, 0.0]], 'f')
    return Geometry(positions, np.tile(np.array(normal, 'f'), (4, 1)), texcoords, np.tile(np.array([dx / length, 0.0, dz / length, 1.0], 'f'), (4, 1)),
                    np.array([0, 1, 2, 0, 2, 3], np.uint32))


def block_geometry(block: Block, base: float = 0.0) -> tuple[list[Geometry], Geometry]:
    """The four walls of ``block`` standing on ``base`` and its roof slab, as ``(walls, roof)``; the walls' bays are those of the block's kind."""
    bay = bridgemap._BAYS[block.kind]
    bay = (bay[0], _FLOOR[block.kind])
    hw, hd = block.width / 2.0, block.depth / 2.0
    corners = [(block.x - hw, block.z - hd), (block.x + hw, block.z - hd), (block.x + hw, block.z + hd), (block.x - hw, block.z + hd)]
    centre = (block.x, block.z)
    out = []
    for i in range(4):
        a, b = corners[i], corners[(i + 1) % 4]
        away = (a[0] + b[0] - centre[0], a[1] + b[1] - centre[1])
        out.append(wall(a, b, base, base + block.height, bay, away))
    roof = surfaces.moved(surfaces.block((block.width + 0.4, 0.6, block.depth + 0.4)), (block.x, base + block.height + 0.3, block.z))
    return out, roof


#: The names on the shopfronts' fascias.
SHOPS = ('Café Marais', 'Boulangerie', 'Pharmacie', 'Librairie', 'Bar Tabac', 'Hôtel du Canal', 'Fleurs', 'Laverie')
_FASCIA_GROUNDS = ((24, 60, 52), (60, 30, 28), (28, 40, 70), (20, 20, 22), (70, 56, 28), (44, 44, 48), (50, 24, 48), (30, 64, 70))
_AWNING_COLOURS = (((190, 40, 36), (236, 230, 214)), ((38, 98, 62), (236, 230, 214)), ((36, 60, 120), (232, 226, 208)), ((214, 168, 40), (236, 230, 214)))
#: Names of facade parts whose quads are single sheets seen from both sides.
_TWO_SIDED = ('awning',)


class DayTown:
    """The nodes of the buildings: ``blocks`` planned by the caller, each wearing its kind's maps (or, with a ``style``, built with real openings, reveals, sills, shopfronts,
    balconies, cornices and a roof), and the roofs of the rest as one shape.

    ``detail`` scales the resolution of the facade maps; ``materials`` is the scene's :class:`~OpenGLContext.bin.showcase.materials.Materials`.
    A styled block that stands within ``near`` metres of the origin along z has every wall's frames, sills, shutters, balconies and awnings; one farther off has
    the walls, reveals and glass.
    """

    def __init__(self, materials: Any, blocks: list[Block], detail: float = 1.0, base: float = 0.15, near: float = 45.0, seed: int = 5) -> None:
        self.m = materials
        self.detail = detail
        self.blocks = blocks
        self.near = near
        self.nodes: list[Any] = []
        self._looks: dict[tuple[str, int], Any] = {}
        self._styled_materials: dict[str, Any] = {}
        self._world: dict[tuple[str, int, int], list[Geometry]] = {}
        grouped: dict[tuple[str, int], list[Geometry]] = {}
        roofs: list[Geometry] = []
        plant = build.Kit()
        rng = np.random.default_rng(seed)
        for block in blocks:
            if block.style:
                self._styled(block, base, rng)
                continue
            walls, roof = block_geometry(block, base)
            grouped.setdefault((block.kind, block.variant), []).extend(walls)
            roofs.append(roof)
            top = base + block.height + 0.6
            if block.width * block.depth > 400.0:
                # plant on the roof: a plant room and a few units
                plant.add(self.m['steel_grey'], surfaces.moved(surfaces.block((block.width * 0.3, 2.6, block.depth * 0.25)), (block.x + float(rng.uniform(-1, 1)) * block.width * 0.2, top + 1.3, block.z)))
                plant.add(self.m['galvanised'], *[surfaces.moved(surfaces.block((2.4, 1.2, 1.8)), (block.x + float(rng.uniform(-0.4, 0.4)) * block.width, top + 0.6, block.z + float(rng.uniform(-0.4, 0.4)) * block.depth))
                                                 for _ in range(2)])
        for key, parts in grouped.items():
            self.nodes.append(build.static_shape(surfaces.merge(parts), self._look(*key)))
        if roofs:
            self.nodes.append(build.static_shape(surfaces.merge(roofs), self.m['roof_tar']))
        self.nodes += plant.shapes()
        for (name, variant, _cell), parts in self._world.items():
            two_sided = name.split(':')[0] in _TWO_SIDED
            self.nodes.append(build.static_shape(surfaces.merge(parts), self._styled_material(name, variant), solid=not two_sided))

    # -- styled blocks --
    def _styled(self, block: Block, base: float, rng: np.random.Generator) -> None:
        """The walls and roof of a block of a facade style, placed in the world."""
        style = bridgefacade.STYLES[block.style]
        hw, hd = block.width / 2.0, block.depth / 2.0
        corners = [(block.x - hw, block.z - hd), (block.x + hw, block.z - hd), (block.x + hw, block.z + hd), (block.x - hw, block.z + hd)]
        centre = np.array([block.x, block.z])
        gap_edge = 0.5 * bridgeplan.VIADUCT.width + 3.0
        full = abs(block.z) < self.near + block.depth
        for index in range(4):
            a, b = np.array(corners[index]), np.array(corners[(index + 1) % 4])
            length = float(np.linalg.norm(b - a))
            ex = (b - a) / length
            normal = np.array([-ex[1], ex[0]])
            if float(normal @ ((a + b) / 2.0 - centre)) < 0.0:
                a, b = b, a
                ex = -ex
                normal = -normal
            facing_axis = abs(normal[1]) > 0.5
            front = facing_axis and float(normal[1]) * -np.sign(block.z) > 0.0
            kit = bridgefacade.FacadeKit()
            if front:
                bridgefacade.build_wall(kit, style, length, block.floors, rng, shop=True, detail='full' if full else 'mid')
            elif not facing_axis and abs(abs(block.x) - gap_edge) < block.width + 2.0 and abs(block.x) < gap_edge + block.width:
                bridgefacade.build_wall(kit, style, length, block.floors, rng, shop=False, detail='full' if full else 'mid')
            else:
                bridgefacade.plain_wall(kit, style, length, block.floors)
            matrix = np.eye(4)
            matrix[:3, 0] = (ex[0], 0.0, ex[1])
            matrix[:3, 2] = (normal[0], 0.0, normal[1])
            matrix[:3, 3] = (a[0], base, a[1])
            self._take(kit, matrix, block)
        roof = bridgefacade.FacadeKit()
        bridgefacade.build_roof(roof, style, block.width, block.depth, 0.0, rng)
        lift = np.eye(4)
        lift[:3, 3] = (block.x, base + block.height, block.z)
        self._take(roof, lift, block)

    def _take(self, kit: bridgefacade.FacadeKit, matrix: np.ndarray, block: Block) -> None:
        """Move ``kit``'s geometry by ``matrix`` into the world and gather it by material and by square of 64 metres."""
        cell = int(np.floor(block.x / 64.0)) * 1000 + int(np.floor(block.z / 64.0))
        for name, parts in kit.parts.items():
            variant = block.variant % 2 if name.startswith(('wall:', 'roof_tile:')) else 0
            self._world.setdefault((name, variant, cell), []).extend(assetkit.transformed(part, matrix) for part in parts)

    def _styled_material(self, name: str, variant: int) -> Any:
        key = '%s#%d' % (name, variant)
        if key not in self._styled_materials:
            self._styled_materials[key] = self._make_material(name, variant)
        return self._styled_materials[key]

    def _make_material(self, name: str, variant: int) -> Any:
        """The material of the facade part ``name``."""
        kind, _, rest = name.partition(':')
        pixels = lambda per_metre: max(16.0, per_metre * self.detail)  # noqa: E731 scales with the scene's detail
        if kind == 'wall':
            style = bridgefacade.STYLES[rest]
            return surfaces.pbr_material(bridgefacade.wall_maps(style, 1 + variant, pixels(110.0 if style.wall == 'brick' else 56.0)), relief=2.5, roughness=1.0, metallic=0.0)
        if kind == 'frame':
            return PhysicalMaterial(baseColor=bridgefacade.STYLES[rest].frame, metallic=0.0, roughness=0.5)
        if kind == 'roof_tile':
            style = bridgefacade.STYLES[rest]
            return surfaces.pbr_material(surfaces.brick(256, courses=16, bricks=8, colour=style.roof_colour, mortar=tuple(0.5 * c for c in style.roof_colour)), relief=3.0, roughness=1.0, metallic=0.0)
        if kind == 'awning':
            material = PhysicalMaterial(baseTexture=ImageDataTexture(image=bridgefacade.awning_image(_AWNING_COLOURS[int(rest) % 4])), baseColor=(1.0, 1.0, 1.0), metallic=0.0, roughness=0.8)
            material.diffuseTransmission = 0.3
            material.diffuseTransmissionColor = (0.6, 0.5, 0.4)
            return material
        if kind == 'fascia':
            index = int(rest) % len(SHOPS)
            picture = bridgedecals.sign_board(SHOPS[index], (512, 128), _FASCIA_GROUNDS[index], (235, 215, 160), seed=index)
            return PhysicalMaterial(baseTexture=ImageDataTexture(image=picture), baseColor=(1.0, 1.0, 1.0), metallic=0.0, roughness=0.5)
        if kind == 'cloth':
            colour = ((0.7, 0.7, 0.66), (0.5, 0.12, 0.1), (0.1, 0.2, 0.5), (0.65, 0.5, 0.08), (0.12, 0.4, 0.22))[int(rest) % 5]
            material = PhysicalMaterial(baseColor=colour, metallic=0.0, roughness=0.9)
            material.diffuseTransmission = 0.3
            material.diffuseTransmissionColor = colour
            return material
        if name == 'glass_room':
            return PhysicalMaterial(baseTexture=ImageDataTexture(image=bridgefacade.interior_atlas(3)), baseColor=(1.0, 1.0, 1.0), metallic=0.0, roughness=0.06)
        if name == 'glass_shop':
            from OpenGLContext.bin.showcase.textures import shop_interior  # noqa: PLC0415 only the shopfronts need it
            from PIL import Image  # noqa: PLC0415 only the shopfronts need it
            return PhysicalMaterial(baseTexture=ImageDataTexture(image=Image.fromarray(shop_interior((512, 256), 5), 'RGB')), baseColor=(0.8, 0.8, 0.8), metallic=0.0, roughness=0.06)
        if name == 'shutter':
            from PIL import Image, ImageDraw  # noqa: PLC0415 only the shutters need it
            picture = Image.new('RGB', (64, 128), (44, 86, 66))
            draw = ImageDraw.Draw(picture)
            for y in range(0, 128, 6):
                draw.line((0, y, 64, y), fill=(24, 52, 38), width=2)
            return PhysicalMaterial(baseTexture=ImageDataTexture(image=picture), baseColor=(1.0, 1.0, 1.0), metallic=0.0, roughness=0.6)
        if name == 'plinth':
            return surfaces.pbr_material(bridgemap.ashlar((5.4, 5.4), pixels(32.0), 77, colour=(0.3, 0.28, 0.25)), relief=2.0, roughness=1.0, metallic=0.0)
        if name == 'roof_flat':
            return PhysicalMaterial(baseColor=(0.09, 0.09, 0.095), metallic=0.0, roughness=0.9)
        table = {'sill': 'kerb', 'metal_dark': 'steel_dark', 'metal_light': 'galvanised', 'plant': 'steel_grey', 'tank': 'corrugated', 'chimney': 'brick'}
        if name in table:
            return self.m[table[name]]
        if name == 'pot':
            return PhysicalMaterial(baseColor=(0.3, 0.12, 0.06), metallic=0.0, roughness=0.8)
        raise KeyError('no facade material called %r' % name)

    def _look(self, kind: str, variant: int) -> Any:
        if (kind, variant) not in self._looks:
            tints = ((0.035, 0.06, 0.07), (0.05, 0.075, 0.1), (0.06, 0.08, 0.06))
            maps, _size = bridgemap.bay_tile(kind, 1 + variant, px_per_m=max(16.0, (128.0 if kind == 'brick' else 48.0) * self.detail), tint=tints[variant % 3])
            self._looks[(kind, variant)] = surfaces.pbr_material(maps, relief=1.6, roughness=1.0, metallic=1.0)
        return self._looks[(kind, variant)]
