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

from OpenGLContext.bin.showcase import bridgemap, bridgeplan, build
from OpenGLContext.scenegraph import surfaces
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

    @property
    def height(self) -> float:
        """The height of the walls: whole floors of the kind's storey height."""
        return self.floors * _FLOOR[self.kind]


def plan_row(seed: int, front: float, away: float, x_from: float, x_to: float, *, gap: float = 0.0, floors: tuple[int, int] = (4, 9),
             widths: tuple[float, float] = (15.0, 30.0), depth: float = 20.0) -> list[Block]:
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
        set_back = float(rng.uniform(0.0, 1.5))
        deep = depth + float(rng.uniform(-3.0, 6.0))
        blocks.append(Block(x + width / 2.0, front + away * (set_back + deep / 2.0), width, deep, int(rng.integers(floors[0], floors[1] + 1)), kind, int(rng.integers(0, 3))))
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


class DayTown:
    """The nodes of the buildings: ``blocks`` planned by the caller, each wearing its kind's maps, and the roofs of all of them as one shape.

    ``detail`` scales the resolution of the facade maps; ``materials`` is the scene's :class:`~OpenGLContext.bin.showcase.materials.Materials`.
    """

    def __init__(self, materials: Any, blocks: list[Block], detail: float = 1.0, base: float = 0.15) -> None:
        self.m = materials
        self.detail = detail
        self.blocks = blocks
        self.nodes: list[Any] = []
        self._looks: dict[tuple[str, int], Any] = {}
        grouped: dict[tuple[str, int], list[Geometry]] = {}
        roofs: list[Geometry] = []
        plant = build.Kit()
        rng = np.random.default_rng(5)
        for block in blocks:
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
        self.nodes.append(build.static_shape(surfaces.merge(roofs), self.m['roof_tar']))
        self.nodes += plant.shapes()

    def _look(self, kind: str, variant: int) -> Any:
        if (kind, variant) not in self._looks:
            tints = ((0.035, 0.06, 0.07), (0.05, 0.075, 0.1), (0.06, 0.08, 0.06))
            maps, _size = bridgemap.bay_tile(kind, 1 + variant, px_per_m=max(16.0, (128.0 if kind == 'brick' else 48.0) * self.detail), tint=tints[variant % 3])
            self._looks[(kind, variant)] = surfaces.pbr_material(maps, relief=1.6, roughness=1.0, metallic=1.0)
        return self._looks[(kind, variant)]
