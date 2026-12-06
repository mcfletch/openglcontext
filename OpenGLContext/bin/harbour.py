"""The canal ``oglc-water-demo`` is set in; no GL, and no water of its own.

A stone-walled canal 12 metres wide running along x, at dusk: quays of cobbles above walls of dressed stone, rows of brick
houses with lit windows behind them, a stone arch bridge across the canal at x = 0, lamps along both quays, a string of coloured
lights on the bridge and a moored boat with a varnished hull, a cabin and a lantern.  Everything is made from
:mod:`OpenGLContext.scenegraph.surfaces`, and the hull of the boat is lofted here as a :class:`~OpenGLContext.scenegraph.surfaces.Geometry`.

The water is a sheet at ``y = 0`` between the quay walls, which the program adds::

    harbour = Harbour()
    scene = harbour.scenery() + harbour.lights()

Coordinates are metres, y up, the water at y = 0 and the quays at :data:`QUAY`.  The canal runs from x = -:data:`LENGTH` / 2 to
:data:`LENGTH` / 2 and its banks are at z = -:data:`HALF_WIDTH` and :data:`HALF_WIDTH`.
"""
from __future__ import annotations

import math
from typing import Any, NamedTuple

import numpy as np

from OpenGLContext.scenegraph import basenodes, surfaces
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial

__all__ = ['BED', 'BOAT_AT', 'HALF_WIDTH', 'Harbour', 'LAMPS', 'LENGTH', 'QUAY', 'arch_height', 'hull']

#: The canal's length along x, half its width across z, the height of the quays and the depth of its bed, in metres.
LENGTH, HALF_WIDTH, QUAY, BED = 120.0, 6.0, 1.4, -2.6
#: Where the boat floats, its place on the water (x, z), and its length, beam and depth in metres.
BOAT_AT = (-9.0, 3.1)
BOAT_SIZE = (9.0, 2.9, 1.3)
#: The lamps' places (x, z): a post and a globe each, the first four also lights.
LAMPS: tuple[tuple[float, float], ...] = (
    (-14.0, -6.7), (-14.0, 6.7), (14.0, -6.7), (14.0, 6.7), (-34.0, -6.7), (-34.0, 6.7), (36.0, -6.7), (36.0, 6.7))
#: The arch of the bridge: half its span, the rise of its crown over the water and the depth of its ring, in metres.
ARCH_HALF, ARCH_RISE, ARCH_RING = 5.6, 2.7, 0.7
#: The bridge's deck height, and its width along the canal.
DECK, BRIDGE_WIDTH = 3.4, 5.0
#: The coloured bulbs strung along the bridge's parapets.
BULBS: tuple[tuple[float, float, float], ...] = ((1.0, 0.12, 0.08), (1.0, 0.65, 0.1), (0.1, 0.85, 0.5), (0.15, 0.4, 1.0), (0.9, 0.1, 0.6))


def arch_height(z: float) -> float:
    """The height over the water of the underside of the bridge's arch at ``z``, 0 where it meets the quay walls."""
    return ARCH_RISE * math.sqrt(max(0.0, 1.0 - (z / ARCH_HALF) ** 2))


def hull(length: float, beam: float, depth: float, stations: int = 28, around: int = 14, repeat: float = 1.5) -> surfaces.Geometry:
    """The lofted hull of a boat: ``length`` along x, ``beam`` across at its widest and ``depth`` from its keel to its gunwale.

    Its sections are U shapes that narrow to a point at the stem and the stern, with a keel line that rises toward both and a sheer line
    that lifts toward them.  The waterline is at y = 0 of a hull whose gunwale is 0.35 of its depth above it.  The texture runs along
    the planks: u along the hull and v round it, ``repeat`` metres to a repeat.
    """
    along = np.linspace(-1.0, 1.0, stations)
    across = np.linspace(-1.0, 1.0, around)
    top = 0.35 * depth
    bottom = top - depth
    positions = np.zeros((stations, around, 3))
    for row, t in enumerate(along):
        end = abs(t)
        half = 0.5 * beam * (1.0 - end ** 2.6) ** 0.62
        sheer = top + 0.22 * depth * end ** 3
        keel = bottom + 0.55 * depth * end ** 2.2
        for column, s in enumerate(across):
            positions[row, column] = (0.5 * length * t, keel + (sheer - keel) * abs(s) ** 1.7, half * s)
    d_along = np.gradient(positions, axis=0)
    d_round = np.gradient(positions, axis=1)
    normals = np.cross(d_round, d_along)
    size = np.linalg.norm(normals, axis=2, keepdims=True)
    normals = np.where(size > 1e-9, normals / np.maximum(size, 1e-9), np.array([0.0, 1.0, 0.0]))
    outward = positions - np.array([0.0, 0.5 * (top + bottom), 0.0])
    flip = np.sum(normals * outward, axis=2).mean() < 0.0
    if flip:
        normals = -normals
    arc = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(positions, axis=1), axis=2).mean(axis=0))])
    texcoords = np.stack(np.broadcast_arrays(positions[..., 0:1] / repeat + 0.5 * length / repeat,
                                             (arc[None, :, None] / repeat)), axis=-1).reshape(stations, around, 2)
    tangent = np.zeros((stations, around, 4))
    tangent[..., 0] = 1.0
    tangent[..., 3] = 1.0
    index = np.arange(stations * around).reshape(stations, around)
    corners = np.stack([index[:-1, :-1], index[1:, :-1], index[1:, 1:], index[:-1, 1:]], axis=-1).reshape(-1, 4)
    triangles = np.concatenate([corners[:, [0, 1, 2]], corners[:, [0, 2, 3]]])
    flat = positions.reshape(-1, 3)[triangles]
    faces = np.cross(flat[:, 1] - flat[:, 0], flat[:, 2] - flat[:, 0])
    if (faces * normals.reshape(-1, 3)[triangles].sum(axis=1)).sum() < 0.0:
        triangles = triangles[:, ::-1]
    return surfaces.Geometry(
        positions.reshape(-1, 3).astype('f'), normals.reshape(-1, 3).astype('f'), texcoords.reshape(-1, 2).astype('f'),
        tangent.reshape(-1, 4).astype('f'), triangles.reshape(-1).astype(np.uint32))


def _fixed(placed: Any) -> Any:
    """The ``Transform`` ``surfaces.shape`` made with its mesh marked static and unique, which the Vulkan pass keeps in pooled storage and draws in a few calls."""
    for child in placed.children:
        child.geometry.static = True
        child.geometry.unique = True
    return placed


class Piece(NamedTuple):
    """A mesh in the harbour's space and what it wears."""

    material: Any
    geometry: surfaces.Geometry


def _slab(size: tuple[float, float, float], at: tuple[float, float, float], repeat: float, turn: tuple[float, float, float, float] = (0, 1, 0, 0)
          ) -> surfaces.Geometry:
    return surfaces.placed(surfaces.block(size, repeat), at, turn)


class Harbour:
    """The canal's scenery and lights, made once.

    :meth:`scenery` is the shapes and :meth:`lights` the lights, the first of which is the moon.  :attr:`boat` is the ``Transform`` the demo
    lets the water move, and :attr:`bulbs` the bridge's string of lights.
    """

    def __init__(self) -> None:
        self.stone = surfaces.pbr_material(surfaces.sandstone(256, colour=(0.46, 0.43, 0.38)), relief=1.5)
        self.cobbles = surfaces.pbr_material(surfaces.tiles(256, count=12, colour=(0.34, 0.32, 0.30), grout=(0.12, 0.11, 0.10), glaze=0.55,
                                                            spread=0.25, seed=31), relief=2.5)
        self.bed = surfaces.pbr_material(surfaces.sandstone(256, colour=(0.20, 0.22, 0.20), seed=9), relief=1.0)
        self.slate = surfaces.pbr_material(surfaces.tiles(128, count=8, colour=(0.16, 0.17, 0.2), grout=(0.06, 0.06, 0.07), glaze=0.4,
                                                          spread=0.1, seed=17))
        self.plaster = surfaces.pbr_material(surfaces.plaster(256, colour=(0.80, 0.74, 0.64)), relief=0.4)
        self.hull = surfaces.pbr_material(surfaces.wood(256, colour=(0.16, 0.40, 0.40), rings=14, seed=41), metallic=0.0, roughness=0.35)
        self.deck = surfaces.pbr_material(surfaces.wood(256, colour=(0.62, 0.42, 0.22), rings=7, seed=42), metallic=0.0)
        self.steel = surfaces.pbr_material(surfaces.brushed_metal(128, surfaces.STEEL, 0.3))
        self.brass = surfaces.pbr_material(surfaces.brushed_metal(128, (0.91, 0.78, 0.42), 0.28, seed=24))
        self.iron = surfaces.pbr_material(surfaces.brushed_metal(128, (0.12, 0.13, 0.14), 0.4, seed=25))
        self.houses = [surfaces.pbr_material(surfaces.brick(256, courses=8, bricks=4, colour=colour, seed=seed), relief=2.0)
                       for seed, colour in enumerate(((0.30, 0.10, 0.055), (0.34, 0.13, 0.07), (0.26, 0.12, 0.08), (0.38, 0.20, 0.12),
                                                      (0.24, 0.10, 0.07)), start=3)]
        self.warm = PhysicalMaterial(baseColor=(1.0, 0.75, 0.4), metallic=0.0, roughness=0.5, emissiveColor=(1.0, 0.55, 0.2), emissiveStrength=1.1)
        self.glass = PhysicalMaterial(baseColor=(0.03, 0.04, 0.05), metallic=0.0, roughness=0.12)
        self.globe = PhysicalMaterial(baseColor=(1.0, 0.85, 0.6), metallic=0.0, roughness=0.3, emissiveColor=(1.0, 0.78, 0.45), emissiveStrength=7.0)
        self.bulbs: list[Any] = []
        self.boat: Any = None
        self._rng = np.random.default_rng(20261206)

    def scenery(self) -> list[Any]:
        """Every shape of the harbour."""
        found: list[Any] = []
        for piece in (*self._banks(), *self._bridge(), *self._lamp_posts(), *self._mooring()):
            found.append(_fixed(surfaces.shape(piece.geometry, piece.material)))
        found.extend(self._houses())
        found.append(self._boat())
        return found

    def lights(self) -> list[Any]:
        """The moon, four of the lamps, two coloured lights on the bridge and the boat's lantern."""
        lit: list[Any] = [basenodes.DirectionalLight(direction=(-0.35, -0.75, -0.55), intensity=0.55, color=(0.45, 0.55, 0.95))]
        for x, z in LAMPS[:4]:
            lit.append(basenodes.PointLight(location=(x, 3.55, z), intensity=40.0, color=(1.0, 0.72, 0.42), attenuation=(1.0, 0.1, 0.12),
                                            radius=40.0))
        lit.append(basenodes.PointLight(location=(0.0, DECK + 1.6, 4.4), intensity=9.0, color=(1.0, 0.15, 0.1), attenuation=(1.0, 0.1, 0.18),
                                        radius=22.0, shadows=False))
        lit.append(basenodes.PointLight(location=(0.0, DECK + 1.6, -4.4), intensity=9.0, color=(0.1, 0.5, 1.0), attenuation=(1.0, 0.1, 0.18),
                                        radius=22.0, shadows=False))
        return lit

    # -- the banks ---------------------------------------------------------------
    def _banks(self) -> list[Piece]:
        wall_height = QUAY - BED
        parts: list[Piece] = [Piece(self.bed, _slab((LENGTH, 0.2, 2 * HALF_WIDTH + 2.0), (0.0, BED - 0.1, 0.0), 1.2))]
        for side in (-1.0, 1.0):
            turn = (0.0, 1.0, 0.0, 0.0 if side < 0 else math.pi)
            parts.append(Piece(self.stone, _slab((LENGTH, wall_height, 1.2), (0.0, 0.5 * (QUAY + BED), side * (HALF_WIDTH + 0.6)), 1.1, turn)))
            parts.append(Piece(self.stone, _slab((LENGTH, 0.22, 1.5), (0.0, QUAY + 0.01, side * (HALF_WIDTH + 0.55)), 1.1)))
            parts.append(Piece(self.cobbles, _slab((LENGTH, 0.4, 9.0), (0.0, QUAY - 0.2, side * (HALF_WIDTH + 5.7)), 2.4)))
        return parts

    def _mooring(self) -> list[Piece]:
        """The iron bollards along the quays."""
        parts = []
        for x in (-20.0, -9.0, -2.0, 8.0, 22.0):
            for side in (-1.0, 1.0):
                parts.append(Piece(self.iron, surfaces.placed(surfaces.block((0.28, 0.45, 0.28), 0.5, 0.05), (x, QUAY + 0.22, side * (HALF_WIDTH + 0.6)))))
        return parts

    # -- the bridge ---------------------------------------------------------------
    def _bridge(self) -> list[Piece]:
        parts: list[Piece] = []
        steps = 18
        for step in range(steps):
            angle = math.pi * (step + 0.5) / steps
            z = -ARCH_HALF * math.cos(angle)
            y = ARCH_RISE * math.sin(angle) + 0.35 * ARCH_RING
            slope = math.atan2(ARCH_RISE * math.cos(angle), ARCH_HALF * math.sin(angle)) if abs(math.sin(angle)) > 1e-3 else math.pi / 2
            span = math.pi * ARCH_HALF / steps * 1.25
            parts.append(Piece(self.stone, _slab((BRIDGE_WIDTH, ARCH_RING, span), (0.0, y, z), 0.9, (1.0, 0.0, 0.0, -slope))))
        width = 1.0
        for column in range(-int(ARCH_HALF + 2), int(ARCH_HALF + 2) + 1):
            z = float(column) * width
            under = arch_height(min(abs(z), ARCH_HALF)) + 0.62 * ARCH_RING if abs(z) < ARCH_HALF else QUAY
            height = DECK - under
            if height > 0.05:
                parts.append(Piece(self.stone, _slab((BRIDGE_WIDTH, height, width * 1.02), (0.0, under + 0.5 * height, z), 1.0)))
        # The deck and its approaches, which step down to the quays on each side in columns of stone.
        parts.append(Piece(self.cobbles, _slab((BRIDGE_WIDTH, 0.2, 2 * ARCH_HALF + 1.0), (0.0, DECK + 0.1, 0.0), 2.4)))
        run, columns = 6.0, 24
        for side in (-1.0, 1.0):
            for step in range(columns):
                share = (step + 0.5) / columns
                top = DECK + 0.2 - (DECK + 0.2 - QUAY) * share
                z = side * (ARCH_HALF + 0.5 + run * share)
                parts.append(Piece(self.stone, _slab((BRIDGE_WIDTH, top - QUAY, run / columns * 1.02), (0.0, 0.5 * (top + QUAY), z), 1.0)))
                parts.append(Piece(self.cobbles, _slab((BRIDGE_WIDTH, 0.06, run / columns * 1.02), (0.0, top + 0.03, z), 2.4)))
            parts.append(Piece(self.stone, _slab((BRIDGE_WIDTH, DECK + 0.2 - QUAY, 0.8), (0.0, 0.5 * (DECK + 0.2 + QUAY), side * (ARCH_HALF + 0.1)), 1.0)))
        for edge in (-1.0, 1.0):
            x = edge * (0.5 * BRIDGE_WIDTH - 0.2)
            length = 2 * ARCH_HALF + 1.0
            parts.append(Piece(self.stone, _slab((0.4, 0.9, length), (x, DECK + 0.65, 0.0), 0.9)))
            parts.append(Piece(self.stone, _slab((0.55, 0.12, length + 0.1), (x, DECK + 1.16, 0.0), 0.9)))
            for side in (-1.0, 1.0):
                for step in range(columns):
                    share = (step + 0.5) / columns
                    top = DECK + 0.2 - (DECK + 0.2 - QUAY) * share
                    parts.append(Piece(self.stone, _slab((0.4, 0.9, run / columns * 1.02), (x, top + 0.45, side * (ARCH_HALF + 0.5 + run * share)), 0.9)))
        self.bulbs = []
        for index in range(-5, 6):
            z = index * ((ARCH_HALF + 0.4) / 5.0)
            for edge in (-1.0, 1.0):
                colour = BULBS[(index + int(edge)) % len(BULBS)]
                material = PhysicalMaterial(baseColor=colour, metallic=0.0, roughness=0.3, emissiveColor=colour, emissiveStrength=5.0)
                parts.append(Piece(material, surfaces.placed(surfaces.sphere(0.1, 10), (edge * (0.5 * BRIDGE_WIDTH - 0.2), DECK + 1.5, z))))
                self.bulbs.append(colour)
        return parts

    # -- lamps --------------------------------------------------------------------
    def _lamp_posts(self) -> list[Piece]:
        parts = []
        for x, z in LAMPS:
            parts.append(Piece(self.iron, surfaces.placed(surfaces.block((0.22, 0.4, 0.22), 0.5, 0.04), (x, QUAY + 0.2, z))))
            parts.append(Piece(self.iron, surfaces.placed(surfaces.cylinder(0.055, 3.2, 10), (x, QUAY + 2.0, z))))
            parts.append(Piece(self.iron, surfaces.placed(surfaces.cylinder(0.14, 0.12, 12), (x, QUAY + 3.55, z))))
            parts.append(Piece(self.globe, surfaces.placed(surfaces.sphere(0.24, 16), (x, QUAY + 3.0 + 0.55, z))))
            parts.append(Piece(self.iron, surfaces.placed(surfaces.block((0.4, 0.08, 0.4), 0.5), (x, QUAY + 3.95, z))))
        return parts

    # -- houses -------------------------------------------------------------------
    def _houses(self) -> list[Any]:
        found: list[Any] = []
        rng = self._rng
        for side in (-1.0, 1.0):
            turn = (0.0, 1.0, 0.0, 0.0 if side < 0 else math.pi)
            x = -LENGTH / 2 + 4.0
            index = 0
            lit_windows: list[surfaces.Geometry] = []
            dark_windows: list[surfaces.Geometry] = []
            frames: list[surfaces.Geometry] = []
            while x < LENGTH / 2 - 6.0:
                width = float(rng.uniform(5.6, 7.4))
                storeys = int(rng.integers(3, 5))
                height = 3.1 * storeys + 0.5
                front = side * (HALF_WIDTH + 9.5)
                found.append(_fixed(surfaces.shape(surfaces.block((width - 0.04, height, 7.0), 1.2),
                                                  self.houses[index % len(self.houses)], (x + 0.5 * width, QUAY + 0.5 * height, front + side * 3.5))))
                found.extend(self._roof(x + 0.5 * width, QUAY + height, front + side * 3.5, width, side))
                for storey in range(storeys):
                    for window in range(2 if width < 6.4 else 3):
                        wx = x + width * (window + 0.5) / (2 if width < 6.4 else 3)
                        wy = QUAY + 1.9 + 3.1 * storey
                        wz = front - side * 0.03
                        target = lit_windows if rng.random() < 0.62 else dark_windows
                        target.append(surfaces.placed(surfaces.panel(0.95, 1.5), (wx, wy, wz), turn))
                        frames.append(surfaces.placed(surfaces.panel(1.2, 1.78), (wx, wy, wz + side * 0.015), turn))
                x += width
                index += 1
            if lit_windows:
                found.append(_fixed(surfaces.shape(surfaces.merge(lit_windows), self.warm)))
            if dark_windows:
                found.append(_fixed(surfaces.shape(surfaces.merge(dark_windows), self.glass)))
            found.append(_fixed(surfaces.shape(surfaces.merge(frames), self.plaster)))
        return found

    def _roof(self, x: float, y: float, z: float, width: float, side: float) -> list[Any]:
        found = []
        pitch = 0.62
        slope = 4.2 / math.cos(pitch) * 0.5
        for face in (-1.0, 1.0):
            found.append(_fixed(surfaces.shape(surfaces.block((width + 0.4, 0.2, slope * 2 * 0.5 + 0.9), 0.8), self.slate,
                                               (x, y + 1.05, z + face * 1.82), (1.0, 0.0, 0.0, -face * pitch))))
        found.append(_fixed(surfaces.shape(surfaces.block((0.7, 2.0, 0.7), 0.8), self.houses[0], (x + 0.3 * width, y + 1.6, z + 0.8))))
        return found

    # -- the boat -----------------------------------------------------------------
    def _boat(self) -> Any:
        length, beam, depth = BOAT_SIZE
        parts = [surfaces.shape(hull(length, beam, depth), self.hull)]
        deck_y = 0.35 * depth - 0.04
        parts.append(surfaces.shape(surfaces.block((length * 0.74, 0.06, beam * 0.78), 1.0), self.deck, (0.0, deck_y, 0.0)))
        parts.append(surfaces.shape(surfaces.block((3.2, 1.15, 1.9), 0.9, 0.12), self.plaster, (-0.7, deck_y + 0.6, 0.0)))
        parts.append(surfaces.shape(surfaces.block((3.3, 0.08, 2.0), 0.9, 0.12), self.deck, (-0.7, deck_y + 1.2, 0.0)))
        windows = [surfaces.placed(surfaces.panel(0.55, 0.42), (-0.7 + 0.8 * step, deck_y + 0.72, 0.96), (0, 1, 0, 0)) for step in (-1, 0, 1)]
        windows += [surfaces.placed(surfaces.panel(0.55, 0.42), (-0.7 + 0.8 * step, deck_y + 0.72, -0.96), (0, 1, 0, math.pi)) for step in (-1, 0, 1)]
        parts.append(surfaces.shape(surfaces.merge(windows), self.warm))
        parts.append(surfaces.shape(surfaces.cylinder(0.05, 4.2, 10), self.steel, (2.4, deck_y + 2.0, 0.0)))
        parts.append(surfaces.shape(surfaces.sphere(0.11, 12), self.globe, (2.4, deck_y + 4.1, 0.0)))
        for z in (-1.0, 1.0):
            parts.append(surfaces.shape(surfaces.block((length * 0.72, 0.05, 0.05), 0.3), self.brass, (0.0, deck_y + 0.55, z * beam * 0.43)))
        parts.append(basenodes.PointLight(location=(2.4, deck_y + 4.0, 0.0), intensity=5.0, color=(1.0, 0.7, 0.35), attenuation=(1.0, 0.1, 0.2),
                                          radius=18.0, shadows=False))
        node = basenodes.Transform(translation=(BOAT_AT[0], 0.0, BOAT_AT[1]), children=parts)
        self.boat = node
        return node
