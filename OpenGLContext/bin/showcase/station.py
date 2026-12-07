"""The petrol station: a sloped canopy on round columns, the shop with its lit windows and rooftop plant, the tyre shop and the islands.

Everything here is built into a :class:`~OpenGLContext.bin.showcase.build.Kit`, in world space, so a building is a few draws.
The canopy's underside carries recessed light panels and its roof edge a red neon tube in an aluminium channel; both are emissive
shapes, which the Vulkan pass turns into lights (``emissiveLights``).  No GL.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np

from OpenGLContext.bin.showcase import build, layout
from OpenGLContext.bin.showcase.materials import DRY
from OpenGLContext.scenegraph import basenodes, lettering, surfaces
from OpenGLContext.scenegraph.surfaces import Geometry

__all__ = ['Station', 'canopy_height', 'dish']

CX0, CX1, CZ0, CZ1, H_LOW, H_HIGH = layout.CANOPY
#: The canopy's slope: rise over run along x.
SLOPE = (H_HIGH - H_LOW) / (CX1 - CX0)
#: The cashier building and the tyre shop: x from, x to, z from, z to, and the height of the roof.
SHOP = (-24.0, -3.0, -24.0, -13.0, 4.4)
TYRE_SHOP = (7.0, 27.0, -24.0, -13.0, 5.6)
#: Pump islands' centres (x) on z, and their length.
ISLANDS = ((-8.0, -4.2), (8.0, -4.2))
ISLAND_LENGTH = 8.0


def canopy_height(x: float) -> float:
    """The height of the canopy's underside at ``x``."""
    return H_LOW + (x - CX0) * SLOPE


def dish(radius: float, depth: float, rings: int = 8, sides: int = 24) -> Geometry:
    """A shallow parabolic dish, rim up along +z, centred on its own axis: a satellite dish's reflector, double sided."""
    r = np.linspace(0.0, radius, rings + 1)
    z = depth * (r / radius) ** 2
    angles = np.linspace(0.0, 2.0 * math.pi, sides, endpoint=False)
    pos = np.array([[ri * math.cos(a), ri * math.sin(a), zi] for ri, zi in zip(r, z) for a in angles], 'f')
    slope = 2.0 * depth * r / (radius * radius)
    nrm = np.array([[-s * math.cos(a), -s * math.sin(a), 1.0] for s in slope for a in angles], 'f')
    nrm /= np.linalg.norm(nrm, axis=1, keepdims=True)
    idx = []
    for i in range(rings):
        for j in range(sides):
            a, b = i * sides + j, i * sides + (j + 1) % sides
            c, d = (i + 1) * sides + j, (i + 1) * sides + (j + 1) % sides
            idx += [a, b, c, b, d, c]
    tri = np.asarray(idx, np.uint32)
    uv = np.column_stack([pos[:, 0], -pos[:, 1]]).astype('f')
    tang = np.tile(np.array([1.0, 0.0, 0.0, 1.0], 'f'), (len(pos), 1))
    return Geometry(pos, nrm.astype('f'), uv, tang, tri)


class Station:
    """The station's nodes, its lights and the places its parts stand, built from ``materials``."""

    def __init__(self, materials: Any, detail: float = 1.0) -> None:
        self.m = materials
        self.detail = detail
        self.kit = build.Kit()
        self.nodes: list[Any] = []
        #: Real light nodes (spots over signs, a floodlight); the emissive shapes are lights without being listed.
        self.lights: list[Any] = []
        #: Where pumps, bins and the like stand, for the scene to place the assets: (name, x, z, yaw).
        self.pump_places: list[tuple[float, float, float]] = []
        self.window_panels: list[Any] = []
        self._canopy()
        self._shop()
        self._tyre_shop()
        self._islands()
        self.nodes += self.kit.shapes()

    # -- helpers ---------------------------------------------------------------
    def _slab(self, material: str, size: tuple[float, float, float], at: tuple[float, float, float], roll: float = 0.0, yaw: float = 0.0,
              repeat: float = 1.0, chamfer: float = 0.0) -> None:
        self.kit.add(self.m[material], build.turned(surfaces.block(size, repeat, chamfer), yaw=yaw, at=at, roll=roll))

    def _on_ground(self, x: float, z: float) -> float:
        return layout.ground_height(x, z)

    # -- canopy ----------------------------------------------------------------
    def _canopy(self) -> None:
        length = CX1 - CX0
        run = math.hypot(length, CX1 * 0 + (H_HIGH - H_LOW))
        depth = CZ1 - CZ0
        mid_x = (CX0 + CX1) / 2.0
        mid_z = (CZ0 + CZ1) / 2.0
        tilt = math.atan2(H_HIGH - H_LOW, length)
        base = canopy_height(mid_x)
        # soffit, slab, fascia: boxes along the slope
        self._slab('canopy_soffit', (run, 0.06, depth), (mid_x, base, mid_z), roll=tilt)
        up = np.array([-math.sin(tilt), math.cos(tilt)])    # the slab's own up, in the xy plane

        def at(offset: float, z: float, along: float = 0.0) -> tuple[float, float, float]:
            fx = mid_x + along * math.cos(tilt) + offset * up[0]
            fy = base + along * math.sin(tilt) + offset * up[1]
            return (fx, fy, z)

        self._slab('canopy_roof', (run + 0.4, 0.46, depth + 0.4), at(0.26, mid_z), roll=tilt, repeat=2.0)
        # front fascia, deeper than the slab, with a red band and the neon channel below it
        self._slab('canopy_white', (run + 0.6, 0.95, 0.2), at(0.12, CZ1 + 0.28), roll=tilt, repeat=2.0)
        self._slab('red_paint', (run + 0.62, 0.16, 0.22), at(-0.18, CZ1 + 0.28), roll=tilt)
        self._slab('alu', (run + 0.5, 0.12, 0.18), at(-0.42, CZ1 + 0.36), roll=tilt)
        neon = build.turned(surfaces.block((run + 0.3, 0.055, 0.055)), at=at(-0.40, CZ1 + 0.45), roll=tilt)
        self.kit.add(self.m['neon_red'], neon)
        # return along the high end: its own channel and tube, as the neon runs round the corner of the roof
        end_x, end_y, _ = at(-0.2, 0.0, run / 2.0)
        self._slab('canopy_white', (0.2, 0.95, depth + 0.4), (end_x + 0.25, end_y + 0.12, mid_z), roll=tilt)
        self.kit.add(self.m['alu'], surfaces.moved(surfaces.block((0.18, 0.12, depth + 0.24)), (end_x + 0.3, end_y - 0.16, mid_z - 0.1)))
        self.kit.add(self.m['neon_red'], surfaces.moved(surfaces.block((0.055, 0.055, depth + 0.1)), (end_x + 0.4, end_y - 0.16, mid_z - 0.1)))
        # a second, thinner tube in amber along the roof's top edge
        self.kit.add(self.m['neon_cyan'], build.turned(surfaces.block((run + 0.2, 0.035, 0.035)), at=at(0.5, CZ1 + 0.29), roll=tilt))
        # light panels in the soffit: two rows, each in a galvanised frame
        panel = self.m['panel']
        for row_z in (CZ0 + 3.0, CZ0 + 7.2):
            for x in np.arange(CX0 + 3.0, CX1 - 2.0, 4.8):
                along = (x - mid_x) / math.cos(tilt)
                self.kit.add(panel, build.turned(surfaces.block((2.0, 0.02, 0.62)), at=at(-0.05, row_z, along), roll=tilt))
                self.kit.add(self.m['galvanised'], build.turned(surfaces.block((2.12, 0.02, 0.74)), at=at(-0.035, row_z, along), roll=tilt))
        # round columns on base plates, front and back rows
        steel = self.m['steel_grey']
        for z in (CZ1 - 0.55, CZ0 + 0.9):
            for x in (CX0 + 3.0, CX0 + 11.0, CX0 + 19.0, CX0 + 27.0):
                gy = self._on_ground(x, z)
                top = canopy_height(x)
                self.kit.add(steel, surfaces.moved(surfaces.cylinder(0.26, top - gy, 28, repeat=1.0), (x, (top + gy) / 2.0, z)))
                self.kit.add(self.m['galvanised'], surfaces.moved(surfaces.block((0.78, 0.04, 0.78)), (x, gy + 0.02, z)))
                for sx in (-1, 1):
                    for sz in (-1, 1):
                        self.kit.add(self.m['chrome'], surfaces.moved(surfaces.cylinder(0.025, 0.05, 6), (x + sx * 0.3, gy + 0.065, z + sz * 0.3)))
                # a collar at the top, and a banded base sleeve
                self.kit.add(self.m['alu'], surfaces.moved(surfaces.cylinder(0.3, 0.12, 28), (x, top - 0.06, z)))
                self.kit.add(self.m['yellow_paint'], surfaces.moved(surfaces.cylinder(0.275, 0.9, 28), (x, gy + 0.5, z)))
                self.kit.add(self.m['rubber'], surfaces.moved(surfaces.cylinder(0.278, 0.06, 28), (x, gy + 0.95, z)))
                # crash rail: a pipe loop, 1 m out from the column on the sides the cars use
                if z == CZ1 - 0.55:
                    for corner in ((-0.7, 0.7), (0.7, 0.7)):
                        self.kit.add(self.m['yellow_paint'], surfaces.moved(surfaces.cylinder(0.06, 1.0, 12), (x + corner[0], gy + 0.5, z + corner[1])))
                    self.kit.add(self.m['yellow_paint'], build.tube((x - 0.7, gy + 0.9, z + 0.7), (x + 0.7, gy + 0.9, z + 0.7), 0.05, 10))
        # signs on the front columns: pump numbers, lit
        self.pump_places = []

    # -- islands -----------------------------------------------------------------
    def _islands(self) -> None:
        for cx, cz in ISLANDS:
            gy = self._on_ground(cx, cz)
            self.kit.add(self.m['kerb'], surfaces.moved(surfaces.block((ISLAND_LENGTH, 0.2, 1.2), repeat=2.0, chamfer=0.1), (cx, gy + 0.1, cz)))
            for end in (-1, 1):
                self.kit.add(self.m['yellow_paint'], surfaces.moved(surfaces.cylinder(0.075, 1.0, 14), (cx + end * (ISLAND_LENGTH / 2.0 - 0.1), gy + 0.7, cz)))
                self.kit.add(self.m['rubber'], surfaces.moved(surfaces.cylinder(0.078, 0.07, 14), (cx + end * (ISLAND_LENGTH / 2.0 - 0.1), gy + 0.75, cz)))
            for k in (-1.8, 1.8):
                self.pump_places.append((cx + k, cz, 0.0))
            # a bin, a squeegee bucket and a fire-point on each island's end
            self.kit.add(self.m['steel_dark'], surfaces.moved(surfaces.cylinder(0.18, 0.55, 16), (cx - 3.0, gy + 0.48, cz + 0.25)))
            self.kit.add(self.m['red_paint'], surfaces.moved(surfaces.block((0.34, 0.7, 0.3)), (cx + 3.2, gy + 0.55, cz - 0.2)))

    # -- shop ----------------------------------------------------------------------
    def _shop(self) -> None:
        x0, x1, z0, z1, top = SHOP
        width, depth = x1 - x0, z1 - z0
        gy = self._on_ground((x0 + x1) / 2.0, z1)
        cx, cz = (x0 + x1) / 2.0, (z0 + z1) / 2.0
        # walls and parapet
        self.kit.add(self.m['wall_cream'], surfaces.moved(surfaces.block((width, top, depth), repeat=3.0), (cx, gy + top / 2.0, cz)))
        self.kit.add(self.m['wall_dark'], surfaces.moved(surfaces.block((width + 0.4, 0.5, depth + 0.4), repeat=3.0), (cx, gy + top + 0.25, cz)))
        self.kit.add(self.m['alu'], surfaces.moved(surfaces.block((width + 0.5, 0.06, depth + 0.5)), (cx, gy + top + 0.52, cz)))
        self.kit.add(self.m['roof'], surfaces.moved(surfaces.block((width, 0.05, depth), repeat=3.0), (cx, gy + top + 0.28, cz)))
        # a plinth, then the glazed front: three big panes between aluminium mullions, a door in the middle
        face = z1 + 0.02
        self.kit.add(self.m['wall_dark'], surfaces.moved(surfaces.block((width, 0.5, 0.12), repeat=2.0), (cx, gy + 0.25, face + 0.04)))
        pane_w, pane_h, sill = 5.6, 2.35, 0.8
        window = self._interior_material()
        pane_x = [cx - 7.0, cx + 7.0]
        door_x = cx
        for px in pane_x:
            self.window_panels.append(build.screen(pane_w, pane_h, (px, gy + sill + pane_h / 2.0, face)))
            self.kit.add(window, self.window_panels[-1])
            # frame: top, bottom and mullions
            for dy in (sill - 0.04, sill + pane_h + 0.04):
                self.kit.add(self.m['alu'], surfaces.moved(surfaces.block((pane_w + 0.2, 0.08, 0.14)), (px, gy + dy, face + 0.05)))
            for dx in (-pane_w / 2.0, 0.0, pane_w / 2.0):
                self.kit.add(self.m['alu'], surfaces.moved(surfaces.block((0.07, pane_h + 0.1, 0.12)), (px + dx, gy + sill + pane_h / 2.0, face + 0.05)))
        # the door: glass in a frame with a push bar, a mat and a light above it
        door_w, door_h = 2.0, 2.2
        panel = build.screen(door_w, door_h, (door_x, gy + door_h / 2.0 + 0.05, face))
        self.window_panels.append(panel)
        self.kit.add(window, panel)
        for dx in (-door_w / 2.0, 0.0, door_w / 2.0):
            self.kit.add(self.m['alu'], surfaces.moved(surfaces.block((0.07, door_h + 0.1, 0.12)), (door_x + dx, gy + door_h / 2.0 + 0.05, face + 0.05)))
        self.kit.add(self.m['alu'], surfaces.moved(surfaces.block((door_w + 0.2, 0.08, 0.14)), (door_x, gy + door_h + 0.12, face + 0.05)))
        for dx in (-0.12, 0.12):
            self.kit.add(self.m['chrome'], build.tube((door_x + dx, gy + 0.9, face + 0.18), (door_x + dx, gy + 1.5, face + 0.18), 0.018, 8))
        # the fascia band over the windows carries the name in channel letters, lit amber
        self.kit.add(self.m['wall_dark'], surfaces.moved(surfaces.block((width - 0.6, 0.95, 0.18), repeat=2.0), (cx, gy + 3.85, face + 0.07)))
        name = lettering.channel_letters('ORRIN MART', height=0.5, depth=0.12, tracking=0.12)
        face_geo, wall_geo = name.face, name.walls
        at_name = (cx, gy + 3.62, face + 0.17)
        self.kit.add(self.m['neon_amber'], surfaces.moved(face_geo, at_name))
        self.kit.add(self.m['chrome'], surfaces.moved(wall_geo, at_name))
        self.kit.add(self.m['neon_cyan'], surfaces.moved(surfaces.block((width - 0.9, 0.04, 0.05)), (cx, gy + 3.33, face + 0.18)))
        self._rooftop(x0, x1, z0, z1, gy + top + 0.52)
        # a blue-white security floodlight on the corner of the shop, washing the forecourt
        self.kit.add(self.m['steel_dark'], surfaces.moved(surfaces.block((0.5, 0.18, 0.3)), (x1 - 0.5, gy + top - 0.4, face + 0.35)))
        self.kit.add(self.m['led_cool'], surfaces.moved(surfaces.block((0.42, 0.02, 0.22)), (x1 - 0.5, gy + top - 0.5, face + 0.38)))
        self.lights.append(basenodes.SpotLight(location=(x1 - 0.5, gy + top - 0.6, face + 0.5), direction=(0.25, -0.8, 0.55), color=(0.7, 0.85, 1.0), intensity=420.0,
                                               radius=30.0, cutOffAngle=0.9, beamWidth=0.5, attenuation=(0.0, 0.0, 1.0), shadows=True))
        # a drainpipe and a lit exit sign
        self.kit.add(self.m['galvanised'], build.tube((x1 - 0.1, gy, z1 + 0.1), (x1 - 0.1, gy + top, z1 + 0.1), 0.05, 10))

    def _interior_material(self) -> Any:
        from PIL import Image

        from OpenGLContext.bin.showcase import textures
        from OpenGLContext.scenegraph.imagedata import ImageDataTexture
        from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial

        picture = Image.fromarray(textures.shop_interior((int(1024 * self.detail ** 0.5) // 8 * 8, 320 // 8 * 8)), 'RGB')
        material = PhysicalMaterial(baseColor=(0.02, 0.025, 0.03), metallic=0.0, roughness=0.05, emissiveColor=(1.0, 0.9, 0.78),
                                    emissiveStrength=4.2, emissiveTexture=ImageDataTexture(image=picture), clearcoat=1.0, clearcoatRoughness=0.02,
                                    **DRY)
        return self.m.add('shop_window', material)

    def _rooftop(self, x0: float, x1: float, z0: float, z1: float, y: float) -> None:
        """Air-conditioning units, vents, a satellite dish, a water tank and the pipes between them, on a flat roof at ``y``."""
        m = self.m
        # three packaged units with grilles and fans
        for ux, uz, uw in ((x0 + 3.0, z0 + 3.0, 2.2), (x0 + 6.2, z0 + 3.4, 1.8), (x1 - 4.0, z0 + 2.8, 2.6)):
            self.kit.add(m['galvanised'], surfaces.moved(surfaces.block((uw, 1.1, 1.3), repeat=0.5), (ux, y + 0.7, uz)))
            self.kit.add(m['steel_dark'], surfaces.moved(surfaces.block((uw + 0.1, 0.06, 1.4)), (ux, y + 1.28, uz)))
            for k in range(int(uw / 0.5)):
                self.kit.add(m['steel_dark'], surfaces.moved(surfaces.block((0.03, 0.8, 0.02)), (ux - uw / 2.0 + 0.3 + k * 0.45, y + 0.7, uz + 0.67)))
            fan = surfaces.moved(surfaces.cylinder(0.4, 0.05, 20), (ux, y + 1.33, uz))
            self.kit.add(m['steel_dark'], fan)
            # a plinth, and the pipe run to the wall
            self.kit.add(m['rubber'], surfaces.moved(surfaces.block((uw + 0.3, 0.12, 1.5)), (ux, y + 0.08, uz)))
            self.kit.add(m['alu'], build.tube((ux + uw / 2.0, y + 0.4, uz), (ux + uw / 2.0 + 1.4, y + 0.4, uz + 0.4), 0.05, 8))
        # roof vents
        for vx, vz in ((x0 + 9.5, z0 + 6.0), (x0 + 11.5, z0 + 6.5), (x1 - 8.0, z0 + 5.5)):
            self.kit.add(m['galvanised'], surfaces.moved(surfaces.cylinder(0.18, 0.5, 14), (vx, y + 0.3, vz)))
            self.kit.add(m['steel_dark'], surfaces.moved(surfaces.cylinder(0.3, 0.06, 14), (vx, y + 0.6, vz)))
        # a water tank on a steel stand
        tx, tz = x1 - 4.0, z1 - 3.5
        for sx in (-0.7, 0.7):
            for sz in (-0.7, 0.7):
                self.kit.add(m['steel_grey'], build.tube((tx + sx, y, tz + sz), (tx + sx, y + 1.6, tz + sz), 0.05, 8))
        self.kit.add(m['steel_grey'], build.tube((tx - 0.7, y + 0.8, tz - 0.7), (tx + 0.7, y + 0.8, tz + 0.7), 0.03, 6), build.tube((tx + 0.7, y + 0.8, tz - 0.7), (tx - 0.7, y + 0.8, tz + 0.7), 0.03, 6))
        self.kit.add(m['corrugated'], surfaces.moved(surfaces.cylinder(0.95, 1.5, 24, repeat=1.0), (tx, y + 2.35, tz)))
        self.kit.add(m['galvanised'], Geometry(*self._cap(tx, y + 3.1, tz)))
        self.kit.add(m['wood'], surfaces.moved(surfaces.block((0.04, 0.9, 0.04)), (tx + 1.0, y + 2.5, tz)))
        # a satellite dish on a pole, turned toward the south-west sky
        dx_, dz_ = x0 + 2.0, z1 - 2.0
        self.kit.add(m['galvanised'], build.tube((dx_, y, dz_), (dx_, y + 1.5, dz_), 0.035, 8))
        reflector = build.turned(dish(0.65, 0.16), yaw=-0.7, pitch=-0.5, at=(dx_, y + 1.9, dz_))
        self.kit.add(m['alu'], reflector)
        feed = build.tube((dx_, y + 1.9, dz_), (dx_ + 0.15, y + 2.15, dz_ + 0.5), 0.015, 6)
        self.kit.add(m['steel_dark'], feed)
        # an antenna and a roof hatch
        self.kit.add(m['steel_grey'], build.tube((x1 - 1.0, y, z0 + 1.0), (x1 - 1.0, y + 4.0, z0 + 1.0), 0.03, 6))
        self.kit.add(m['red_paint'], surfaces.moved(surfaces.block((0.9, 0.55, 0.9)), (x1 - 6.5, y + 0.3, z0 + 1.8)))
        self.kit.add(m['neon_red'], surfaces.moved(surfaces.sphere(0.06, 8), (x1 - 1.0, y + 4.05, z0 + 1.0)))

    def _cap(self, tx: float, ty: float, tz: float) -> tuple[Any, ...]:
        """The upper half of a sphere, as a tank's domed lid, at ``(tx, ty, tz)``."""
        sph = surfaces.sphere(0.95, 18)
        keep = sph.positions[:, 1] >= -0.02
        remap = -np.ones(len(sph.positions), int)
        remap[keep] = np.arange(int(keep.sum()))
        tri = sph.indices.reshape(-1, 3)
        valid = keep[tri].all(axis=1)
        flat = surfaces.moved(sph, (tx, ty - 0.9, tz))
        return (flat.positions[keep], flat.normals[keep], flat.texcoords[keep], flat.tangents[keep], remap[tri[valid]].ravel().astype(np.uint32))

    # -- tyre shop ---------------------------------------------------------------
    def _tyre_shop(self) -> None:
        m = self.m
        x0, x1, z0, z1, top = TYRE_SHOP
        width, depth = x1 - x0, z1 - z0
        cx, cz = (x0 + x1) / 2.0, (z0 + z1) / 2.0
        gy = self._on_ground(cx, z1)
        self.kit.add(m['wall_teal'], surfaces.moved(surfaces.block((width, top, depth), repeat=3.0), (cx, gy + top / 2.0, cz)))
        self.kit.add(m['wall_dark'], surfaces.moved(surfaces.block((width + 0.4, 0.45, depth + 0.4)), (cx, gy + top + 0.22, cz)))
        self.kit.add(m['roof'], surfaces.moved(surfaces.block((width, 0.05, depth), repeat=3.0), (cx, gy + top + 0.25, cz)))
        face = z1 + 0.02
        # the roll-up door, half raised: slats below the rolled-up barrel, a dark bay above them
        door_w, door_h = 4.6, 3.7
        door_x = x0 + 5.0
        self.kit.add(m['steel_dark'], surfaces.moved(surfaces.panel(door_w + 0.3, door_h + 0.3), (door_x, gy + (door_h + 0.3) / 2.0, face - 0.01)))
        slat_h = 1.5
        self.kit.add(m['rolldoor'], surfaces.moved(surfaces.panel(door_w, slat_h, repeat=1.2), (door_x, gy + door_h - 0.18 - slat_h / 2.0 + 0.0, face + 0.03)))
        self.kit.add(m['rolldoor'], Geometry(*self._horizontal(surfaces.cylinder(0.16, door_w, 16), (door_x, gy + door_h + 0.2, face + 0.18))))
        # the bay lit from inside: a warm strip along the ceiling
        self.kit.add(m['window_warm'], surfaces.moved(surfaces.block((door_w - 0.4, 0.05, 0.1)), (door_x, gy + door_h - 0.1, face - 0.05)))
        # a side window and a door with their frames
        sw_x = x0 + 12.0
        self.kit.add(self.m['window_warm'], surfaces.moved(surfaces.panel(2.6, 1.5), (sw_x, gy + 1.9, face)))
        for dx in (-1.35, 1.35):
            self.kit.add(m['alu'], surfaces.moved(surfaces.block((0.08, 1.64, 0.1)), (sw_x + dx, gy + 1.9, face + 0.04)))
        for dy in (1.07, 2.73):
            self.kit.add(m['alu'], surfaces.moved(surfaces.block((2.78, 0.08, 0.1)), (sw_x, gy + dy, face + 0.04)))
        self.kit.add(m['steel_dark'], surfaces.moved(surfaces.panel(1.0, 2.1), (x1 - 1.8, gy + 1.05, face)))
        # the painted sign across the top of the front
        sign = self._painted_sign()
        self.kit.add(sign, build.screen(12.0, 3.0, (cx - 1.0, gy + top - 1.6, face + 0.01)))
        self.kit.add(self.m['neon_cyan'], surfaces.moved(surfaces.block((12.2, 0.05, 0.06)), (cx - 1.0, gy + top - 0.05, face + 0.07)))
        self.kit.add(self.m['neon_cyan'], surfaces.moved(surfaces.block((12.2, 0.05, 0.06)), (cx - 1.0, gy + top - 3.12, face + 0.07)))
        self.kit.add(self.m['neon_magenta'], surfaces.moved(surfaces.block((0.06, top - 0.3, 0.06)), (x0 + 0.15, gy + (top - 0.3) / 2.0 + 0.1, face + 0.1)))
        # painted bays on the forecourt in front of it
        for bx in np.arange(x0 + 1.0, x1 - 1.0, 2.8):
            self.kit.add(self.m['paint_white'], surfaces.moved(surfaces.block((0.1, 0.008, 4.6)), (float(bx), layout.ground_height(float(bx), z1 + 3.5) + 0.004, z1 + 3.4)))
        # two gooseneck lamps light it from above
        for lx in (cx - 5.0, cx + 3.0):
            self.kit.add(m['steel_dark'], build.tube((lx, gy + top - 0.1, face + 0.1), (lx, gy + top + 0.25, face + 0.55), 0.03, 6))
            self.kit.add(m['steel_dark'], build.tube((lx, gy + top + 0.25, face + 0.55), (lx, gy + top + 0.1, face + 0.9), 0.03, 6))
            self.kit.add(m['steel_dark'], surfaces.moved(surfaces.cylinder(0.12, 0.2, 14), (lx, gy + top + 0.05, face + 0.95)))
            self.kit.add(m['led_cool'], surfaces.moved(surfaces.block((0.18, 0.02, 0.18)), (lx, gy + top - 0.06, face + 0.95)))
            spot = basenodes.SpotLight(location=(lx, gy + top + 0.0, face + 0.95), direction=(0.0, -0.75, -0.62), color=(1.0, 0.95, 0.85),
                                       intensity=26.0, radius=9.0, cutOffAngle=0.8, beamWidth=0.5, attenuation=(1.0, 0.0, 0.05), shadows=False)
            self.lights.append(spot)

    @staticmethod
    def _horizontal(geometry: Geometry, at: tuple[float, float, float]) -> tuple[Any, ...]:
        """A cylinder laid along x, at ``at``."""
        laid = surfaces.placed(geometry, at, (0.0, 0.0, 1.0, math.pi / 2.0))
        return (laid.positions, laid.normals, laid.texcoords, laid.tangents, laid.indices)

    def _painted_sign(self) -> Any:
        from OpenGLContext.bin.showcase import textures

        maps = textures.painted_sign(['TALLOW TYRES', 'WHEELS  -  BRAKES  -  BATTERIES'], (int(1536 * self.detail ** 0.5) // 4 * 4, int(384 * self.detail ** 0.5) // 4 * 4))
        return self.m.add('tallow_sign', surfaces.pbr_material(maps, relief=1.0, roughness=1.0, metallic=0.0))
