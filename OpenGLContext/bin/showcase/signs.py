"""The signs: a lattice mast carrying a giant tyre and a neon arrow with channel letters, a price totem and a blade sign.  No GL.

The mast is built from tubes (:mod:`~OpenGLContext.bin.showcase.mast`).  The tyre is a torus with cut tread blocks and lettered
sidewalls, lit by two spot lights and ringed by a neon bead; its wheel is a chrome rim with spokes and an emissive hub.  The arrow
is a dark back-box extruded from an outline, edged by a neon tube, carrying letters extruded from a typeface
(:func:`~OpenGLContext.scenegraph.lettering.channel_letters`) whose faces glow and whose returns are chrome; the back has a service
door, cable conduit runs down the mast to a junction box.  The price totem's digits are a texture that :meth:`Signs.set_prices`
changes.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np

from OpenGLContext.bin.showcase import build, layout, mast, textures
from OpenGLContext.bin.showcase.materials import DRY
from OpenGLContext.scenegraph import basenodes, lettering, surfaces
from OpenGLContext.scenegraph.surfaces import Geometry

__all__ = ['ARROW', 'FUELS', 'Signs']

#: The arrow sign's outline in metres about its centre, pointing to -x: tip, head, shaft.
ARROW: tuple[tuple[float, float], ...] = (
    (-2.7, 0.0), (-1.25, 1.15), (-1.25, 0.58), (2.55, 0.58), (2.55, -0.58), (-1.25, -0.58), (-1.25, -1.15))
#: The fuels and their prices the totem lists, per litre.
FUELS: tuple[tuple[str, str], ...] = (('REGULAR', '1.89'), ('PREMIUM', '2.04'), ('DIESEL', '1.95'))


def _inset(points: tuple[tuple[float, float], ...], by: float) -> np.ndarray:
    """``points`` pulled in toward their centroid by ``by`` metres, an outline's inner edge, for a convex-ish shape."""
    p = np.asarray(points, 'f8')
    c = p.mean(axis=0)
    d = p - c
    n = np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-9)
    return np.asarray(p - d / n * by)


def _loop(points: np.ndarray, radius: float, z: float, sides: int = 6) -> list[Geometry]:
    """A closed tube round ``points`` (an (x, y) loop) at depth ``z``."""
    out = []
    for a, b in zip(points, np.roll(points, -1, axis=0)):
        if np.linalg.norm(b - a) > 1e-6:
            out.append(build.tube((a[0], a[1], z), (b[0], b[1], z), radius, sides))
    return out


class Signs:
    """The sign nodes built into ``kit``-style merged shapes; ``at`` is the mast's foot."""

    def __init__(self, materials: Any, at: tuple[float, float, float] = (19.0, 0.0, 5.5), height: float = 17.0, detail: float = 1.0,
                 totem_at: tuple[float, float, float] = (-27.0, 0.0, 6.5)) -> None:
        self.m = materials
        self.at = at
        self.height = height
        self.detail = detail
        self.kit = build.Kit()
        self.nodes: list[Any] = []
        self.lights: list[Any] = []
        self.mast = mast.lattice_mast((at[0], at[1], at[2]), height, 1.9, 0.9, panels=9)
        self.tyre_centre = (at[0], at[1] + height + 1.6, at[2] + 0.7)
        self.price_material: Any = None
        self.price_node: Any = None
        self.price_texture: Any = None
        self._mast()
        self._tyre()
        self._arrow()
        self._totem(totem_at)
        self.nodes += self.kit.shapes()

    # -- the mast --------------------------------------------------------------------
    def _mast(self) -> None:
        m = self.m
        x, y, z = self.at
        galv = m['galvanised']
        self.kit.add(galv, *self.mast.legs)
        self.kit.add(galv, *self.mast.rings, *self.mast.braces)
        self.kit.add(m['galvanised'], *self.mast.plates)
        # concrete footing: a plinth with anchor bolts, and a collar of grout
        gy = layout.ground_height(x, z)
        self.kit.add(m['footing'], surfaces.moved(surfaces.block((2.7, 0.35, 2.7), repeat=1.5, chamfer=0.06), (x, gy + 0.175, z)))
        for sx in (-1, 1):
            for sz in (-1, 1):
                half = self.mast.half_widths[0]
                self.kit.add(m['chrome'], surfaces.moved(surfaces.cylinder(0.04, 0.12, 8), (x + sx * half, gy + 0.41, z + sz * half)))
        # platforms with rails at two levels, and a ladder up the back
        for level in (self.mast.levels[3], self.mast.levels[6]):
            half = self.mast.width_at(level) + 0.1
            self.kit.add(m['steel_grey'], surfaces.moved(surfaces.block((2 * half + 0.5, 0.04, 2 * half + 0.5), repeat=1.0), (x, level, z)))
            for sx in (-1, 1):
                for k in (0.5, 1.0):
                    self.kit.add(m['steel_grey'], build.tube((x + sx * (half + 0.2), level + k, z - half - 0.2), (x + sx * (half + 0.2), level + k, z + half + 0.2), 0.02, 6))
        self.kit.add(m['galvanised'], build.tube((x - 0.25, 0.0, z - self.mast.half_widths[0] - 0.05), (x - 0.25, self.height, z - self.mast.width_at(self.height) - 0.05), 0.02, 6),
                     build.tube((x + 0.25, 0.0, z - self.mast.half_widths[0] - 0.05), (x + 0.25, self.height, z - self.mast.width_at(self.height) - 0.05), 0.02, 6))
        for level in np.arange(0.6, self.height, 0.4):
            w = self.mast.width_at(level)
            self.kit.add(m['galvanised'], build.tube((x - 0.25, level, z - w - 0.05), (x + 0.25, level, z - w - 0.05), 0.012, 5))
        # cable conduit down the front-left leg to a junction box at head height, with clamps
        leg_x, leg_z = x - self.mast.width_at(0.0) - 0.14, z + self.mast.width_at(0.0) + 0.02
        top_x, top_z = x - self.mast.width_at(self.height - 2.0) - 0.14, z + self.mast.width_at(self.height - 2.0) + 0.02
        self.kit.add(m['rubber'], build.tube((leg_x, gy, leg_z), (top_x, self.height - 2.0, top_z), 0.04, 8))
        for level in np.linspace(0.6, self.height - 2.2, 11):
            fx = leg_x + (top_x - leg_x) * level / (self.height - 2.0)
            fz = leg_z + (top_z - leg_z) * level / (self.height - 2.0)
            self.kit.add(m['steel_grey'], surfaces.moved(surfaces.block((0.1, 0.05, 0.1)), (fx, level, fz)))
        self.kit.add(m['steel_grey'], surfaces.moved(surfaces.block((0.5, 0.6, 0.25)), (leg_x - 0.05, 1.7, leg_z + 0.1)))
        # a red aircraft lamp on the head
        self.kit.add(m['beacon_red'], surfaces.moved(surfaces.sphere(0.12, 10), (x, self.height + 4.25, z + 0.1)))

    # -- the tyre ------------------------------------------------------------------------
    def _tyre(self) -> None:
        m = self.m
        cx, cy, cz = self.tyre_centre
        major, minor = 2.0, 0.62
        tyre_maps = textures.tyre_rubber((int(2048 * self.detail ** 0.5) // 4 * 4, int(512 * self.detail ** 0.5) // 4 * 4))
        tyre_material = self.m.add('giant_tyre', surfaces.pbr_material(tyre_maps, relief=3.0, roughness=1.0, metallic=0.0))
        tread = build.torus_tread(major, minor, around=144, section=30, blocks=26)
        self.kit.add(tyre_material, surfaces.moved(tread, (cx, cy, cz)))
        # alloy wheel in the hole: a rim ring, five spokes and a lit hub cap, a little behind the tyre's face
        inner = major - minor * 0.92
        rim_z = cz - 0.18
        self.kit.add(m['steel_grey'], Geometry(*_along_z(surfaces.cylinder(inner, 0.5, 40, repeat=1.0), (cx, cy, rim_z))))
        # a thin neon ring behind the tyre: the tyre stands in front of a glowing halo
        self.kit.add(m['neon_magenta'], surfaces.moved(build.ring(major + minor + 0.12, major + minor + 0.2, 72), (cx, cy, cz - 0.55)))
        spokes = []
        for k in range(5):
            a = 2.0 * math.pi * k / 5.0 + 0.3
            spokes.append(build.bar((cx + 0.28 * math.cos(a), cy + 0.28 * math.sin(a), rim_z + 0.05),
                                    (cx + (inner - 0.05) * math.cos(a), cy + (inner - 0.05) * math.sin(a), rim_z + 0.05), 0.24, 0.1))
        self.kit.add(m['alu'], *spokes)
        self.kit.add(m['steel_dark'], surfaces.moved(build.disc(inner, 40, at=(0, 0, 0)), (cx, cy, rim_z - 0.05)))
        self.kit.add(m['neon_red_dim'], surfaces.moved(build.disc(0.34, 24), (cx, cy, rim_z + 0.11)))
        self.kit.add(m['chrome'], Geometry(*_along_z(surfaces.cylinder(0.36, 0.1, 24), (cx, cy, rim_z + 0.06))))
        # a neon bead round the inside of the tyre's face, and a red neon ring on the rim's lip
        ring_pts = np.array([[cx + (inner + 0.02) * math.cos(a), cy + (inner + 0.02) * math.sin(a)] for a in np.linspace(0, 2 * math.pi, 72, endpoint=False)])
        self.kit.add(m['neon_amber_dim'], *_loop(ring_pts, 0.03, rim_z + 0.28, 5))
        # two spot lights from below wash the tyre
        for dx in (-1.6, 1.6):
            self.lights.append(basenodes.SpotLight(
                location=(cx + dx, cy - major - 1.3, cz + 3.0), direction=(-dx * 0.08, 0.8, -0.6), color=(1.0, 0.9, 0.78), intensity=130.0,
                radius=16.0, cutOffAngle=0.5, beamWidth=0.3, attenuation=(1.0, 0.0, 0.04), shadows=False))
        # a bracket frame behind the tyre to the mast head: two arms and a hoop
        x, y, z = self.at
        top = self.height
        for dx in (-0.35, 0.35):
            self.kit.add(m['galvanised'], build.tube((x + dx, top, z), (cx + dx * 2.5, cy - major + 0.1, cz - 0.4), 0.05, 8))
        self.kit.add(m['galvanised'], build.tube((x - 0.4, top + 0.1, z - 0.2), (x + 0.4, top + 0.1, z - 0.2), 0.05, 8))
        self.kit.add(m['galvanised'], build.tube((cx - 1.2, cy - major + 0.05, cz - 0.45), (cx + 1.2, cy - major + 0.05, cz - 0.45), 0.06, 8))

    # -- the arrow -------------------------------------------------------------------------
    def _arrow(self) -> None:
        m = self.m
        x, y, z = self.at
        ax, ay, az = x - 0.4, self.height - 5.3, z + 1.5
        back = lettering.extrude_outline(ARROW, 0.4)
        # dark glossy panel and its returns, the whole thing leaning forward from the mast's front by a bracket
        at = (ax, ay, az)
        self.kit.add(m['steel_dark'], surfaces.moved(back.walls, at), surfaces.moved(back.back, at))
        panel = lettering.extrude_outline(_inset(ARROW, 0.1), 0.02)
        self.kit.add(m['red_paint'], surfaces.moved(panel.face, (ax, ay, az + 0.2)))
        # a double neon outline in cyan on the panel's edge, and an amber inner one
        outer = _loop(_inset(ARROW, 0.17) + np.array([ax, ay]), 0.032, az + 0.23, 6)
        inner = _loop(_inset(ARROW, 0.34) + np.array([ax, ay]), 0.026, az + 0.23, 6)
        self.kit.add(m['neon_cyan'], *outer)
        self.kit.add(m['neon_amber'], *inner)
        # channel letters: lit faces, chrome returns
        name = lettering.channel_letters('ORRIN', height=0.62, depth=0.34, tracking=0.1)
        word_at = (ax - 0.05, ay - 0.05, az + 0.34)
        self.kit.add(m['neon_red'], surfaces.moved(name.face, word_at))
        self.kit.add(m['chrome'], surfaces.moved(name.walls, word_at))
        # the line of small lettering under it
        sub = lettering.channel_letters('FUEL  24 HR', height=0.17, depth=0.1, tracking=0.2)
        sub_at = (ax - 0.05, ay - 0.62, az + 0.28)
        self.kit.add(m['neon_amber'], surfaces.moved(sub.face, sub_at))
        self.kit.add(m['chrome'], surfaces.moved(sub.walls, sub_at))
        # brackets from the mast to the back-box, a service door with a hinge and handle, a power box
        for dy in (-0.8, 0.8):
            self.kit.add(m['galvanised'], build.tube((x, ay + dy, z), (ax - 0.5, ay + dy, az - 0.25), 0.045, 8),
                         build.tube((x + 0.5, ay + dy, z), (ax + 1.2, ay + dy, az - 0.25), 0.045, 8))
        self.kit.add(m['steel_grey'], surfaces.moved(surfaces.block((0.8, 0.7, 0.03)), (ax + 1.4, ay - 0.05, az - 0.215)))
        self.kit.add(m['chrome'], surfaces.moved(surfaces.block((0.06, 0.06, 0.04)), (ax + 1.15, ay - 0.05, az - 0.25)))
        self.kit.add(m['steel_dark'], surfaces.moved(surfaces.block((0.04, 0.3, 0.04)), (ax + 1.8, ay + 0.2, az - 0.25)))
        # the sign's feed: a conduit from the junction box up to the back of the box
        self.kit.add(m['rubber'], build.tube((x - self.mast.width_at(self.height - 2.0) - 0.14, self.height - 2.0, z + self.mast.width_at(self.height - 2.0) + 0.02),
                                             (ax + 2.0, ay - 0.4, az - 0.25), 0.03, 8))

    # -- price totem ------------------------------------------------------------------------
    def _totem(self, at: tuple[float, float, float]) -> None:
        m = self.m
        x, _, z = at
        gy = layout.ground_height(x, z)
        # a steel box column on a footing, and a lit board: header, three fuels, footer
        self.kit.add(m['footing'], surfaces.moved(surfaces.block((1.1, 0.3, 1.1), repeat=1.0, chamfer=0.05), (x, gy + 0.15, z)))
        self.kit.add(m['steel_grey'], surfaces.moved(surfaces.block((0.42, 5.2, 0.42), chamfer=0.04), (x, gy + 2.9, z)))
        board_h, board_w = 3.5, 2.0
        by = gy + 5.5 + board_h / 2.0 - 0.3
        self.kit.add(m['steel_dark'], surfaces.moved(surfaces.block((board_w + 0.2, board_h + 0.2, 0.34), repeat=1.0), (x, by, z)))
        self.kit.add(m['red_paint'], surfaces.moved(surfaces.block((board_w + 0.26, 0.32, 0.38)), (x, by + board_h / 2.0 + 0.2, z)))
        self.price_material = self._price_material()
        self.price_node = build.screen(board_w, board_h - 0.5, (x, by - 0.2, z + 0.175))
        self.kit.add(self.price_material, self.price_node)
        self.kit.add(m['neon_red'], surfaces.moved(surfaces.block((board_w, 0.05, 0.05)), (x, by + board_h / 2.0 - 0.0, z + 0.2)))
        name = lettering.channel_letters('ORRIN', height=0.25, depth=0.1, tracking=0.1)
        self.kit.add(m['neon_red'], surfaces.moved(name.face, (x, by + board_h / 2.0 + 0.1, z + 0.2)))
        self.kit.add(m['chrome'], surfaces.moved(name.walls, (x, by + board_h / 2.0 + 0.1, z + 0.2)))
        self.totem_at = (x, by, z)

    def _price_material(self) -> Any:
        from OpenGLContext.scenegraph.imagedata import ImageDataTexture
        from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial

        self._price_size = (int(256 * self.detail ** 0.5) * 2, int(448 * self.detail ** 0.5) * 2)
        texture = ImageDataTexture(image=textures.price_board(FUELS, self._price_size, name='ORRIN'))
        material = PhysicalMaterial(baseColor=(0.03, 0.03, 0.03), metallic=0.0, roughness=0.3, emissiveColor=(1.0, 0.9, 0.75), emissiveStrength=3.4,
                                    emissiveTexture=texture, **DRY)
        self.price_texture = texture
        return self.m.add('price_board', material)

    def set_prices(self, rows: tuple[tuple[str, str], ...]) -> None:
        """Re-paint the totem's digits: ``rows`` of (fuel, price)."""
        self.price_texture.image = textures.price_board(rows, self._price_size, name='ORRIN')


def _along_z(geometry: Geometry, at: tuple[float, float, float]) -> tuple[Any, ...]:
    """A cylinder built along y laid along z, at ``at``: the axis of a wheel hub."""
    laid = surfaces.placed(geometry, at, (1.0, 0.0, 0.0, math.pi / 2.0))
    return (laid.positions, laid.normals, laid.texcoords, laid.tangents, laid.indices)
