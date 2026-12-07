"""The ground: forecourt concrete that falls to the road in slabs, a trench drain, kerbs with a gutter and a crowned asphalt road.

The forecourt is a grid of patches, each a surface over :func:`~OpenGLContext.bin.showcase.layout.ground_height` with a texture
made for its place (joints, stains, tyre marks, cracks and a repair; ``textures.concrete_apron``), so the concrete is dished
where water would stand and falls toward the gutter.  The road is laid in patches of one length with the paint continuing
across them.  No GL.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np

from OpenGLContext.bin.showcase import build, layout, textures
from OpenGLContext.scenegraph import basenodes, surfaces
from OpenGLContext.scenegraph.surfaces import Geometry

__all__ = ['Ground', 'drain_grate']

#: The slab patches' size: x across and z deep.
PATCH = (8.0, 7.9)
#: The road's patches: the length of one in metres.
ROAD_PATCH = 32.0
#: Where the road's markings and covers are, by world x.
CROSSWALKS = (-13.0, 38.0)
MANHOLES = ((-70.0, 5.8), (-1.0, 3.0), (52.0, 6.1), (20.0, 2.2))
ARROWS = ((-44.0, 6.4), (62.0, 2.2))


def drain_grate(x0: float, x1: float, z: float, width: float = 0.34) -> tuple[list[Geometry], list[Geometry], list[Geometry]]:
    """A trench drain along x from ``x0`` to ``x1`` centred on ``z``: the dark channel, the bars across it and the edge rails.

    The bars are 12 mm wide with 33 mm between them and stand in a channel whose floor is a dark strip; the geometry is made as
    pieces for the caller to give a material each.
    """
    floors, bars, rails = [], [], []
    length = x1 - x0
    segments = max(1, int(round(length / 2.0)))
    for i in range(segments):
        a = x0 + length * i / segments
        b = x0 + length * (i + 1) / segments
        y = layout.ground_height((a + b) / 2.0, z)
        floors.append(surfaces.moved(surfaces.block((b - a, 0.018, width)), ((a + b) / 2.0, y + 0.009, z)))
        pitch = 0.045
        count = int((b - a) / pitch)
        for k in range(count):
            bx = a + (k + 0.5) * pitch + 0.0
            bars.append(surfaces.moved(surfaces.block((0.012, 0.016, width - 0.04)), (bx, y + 0.016, z)))
        for side in (-1, 1):
            rails.append(surfaces.moved(surfaces.block((b - a, 0.03, 0.03)), ((a + b) / 2.0, y + 0.015, z + side * (width / 2.0))))
    return floors, bars, rails


class Ground:
    """The nodes of the ground.  ``detail`` scales the resolution of every map (1.0 is the shipped one)."""

    def __init__(self, materials: Any, detail: float = 1.0) -> None:
        self.materials = materials
        self.detail = detail
        self.nodes: list[Any] = []
        self._build()

    # -- materials -------------------------------------------------------------
    def _apron_variants(self) -> list[Any]:
        found = []
        for seed in (1, 2, 3):
            maps = textures.concrete_apron(PATCH, 192.0 * self.detail, seed, wear=1.0 + 0.2 * seed % 3, stains=5 + seed, cracks=4 + seed,
                                           patches=1 if seed != 2 else 2, tyre_marks=2 + seed,
                                           colour=((0.34, 0.335, 0.32), (0.30, 0.31, 0.33), (0.37, 0.35, 0.31))[seed - 1])
            found.append(surfaces.pbr_material(maps, relief=2.5, roughness=1.0, metallic=0.0))
        return found

    def _road_patch(self, index: int, x0: float) -> Any:
        crosswalks = [c for c in CROSSWALKS if x0 <= c < x0 + ROAD_PATCH - 3.2]
        manholes = [m for m in MANHOLES if x0 <= m[0] < x0 + ROAD_PATCH]
        arrows = [a for a in ARROWS if x0 <= a[0] < x0 + ROAD_PATCH - 1.5]
        maps = textures.asphalt_road(ROAD_PATCH, layout.KERB_FAR - layout.KERB_NEAR - 0.7, 48.0 * self.detail, 11 + index, x0=x0,
                                     crosswalks=crosswalks, manholes=manholes, arrows=arrows)
        return surfaces.pbr_material(maps, relief=1.6, roughness=1.0, metallic=0.0)

    # -- pieces ----------------------------------------------------------------
    def _apron(self) -> None:
        x_a, x_b, z_a, z_b = layout.APRON
        columns = int(round((x_b - x_a) / PATCH[0]))
        rows = int(round((z_b - z_a) / PATCH[1]))
        variants = self._apron_variants()
        width = (x_b - x_a) / columns
        depth = (z_b - z_a) / rows
        for i in range(columns):
            for j in range(rows):
                bounds = (x_a + i * width, x_a + (i + 1) * width, z_a + j * depth, z_a + (j + 1) * depth)
                found = self._features(bounds)
                if found is None:
                    material, mirror = variants[(i * 2 + j * 3) % 3], bool((i + j) % 2)
                else:
                    maps = textures.concrete_apron(PATCH, 192.0 * self.detail, 40 + 7 * i + j, wear=0.8, stains=3, cracks=3, patches=1, tyre_marks=1, features=found)
                    material, mirror = surfaces.pbr_material(maps, relief=2.5, roughness=1.0, metallic=0.0), False
                patch = build.grid_surface(*bounds, layout.ground_height, step=1.0, repeat=(width, depth), mirror_u=mirror)
                self.nodes.append(build.static_shape(patch, material))

    @staticmethod
    def _features(bounds: tuple[float, float, float, float]) -> textures.Features | None:
        """What the forecourt's oil, tyre marks, wet edges, bays and drain streaks put in the patch over ``bounds``, in the patch's own metres."""
        x0, x1, z0, z1 = bounds

        def inside(x: float, z: float, r: float) -> bool:
            return x0 - r <= x <= x1 + r and z0 - r <= z <= z1 + r
        oil = tuple((x - x0, z - z0, r) for x, z, r in layout.OIL if inside(x, z, r))
        arcs = tuple((cx - x0, cz - z0, r, a, s) for cx, cz, r, a, s in layout.ARCS if inside(cx, cz, r))
        rings = tuple((x - x0, z - z0, r * 0.95) for x, z, r, _ in layout.DISHES if inside(x, z, r))
        bays = tuple((x - x0, z - z0, length, bay, count) for x, z, length, bay, count in layout.BAYS
                     if x < x1 and x + bay * count > x0 and z < z1 and z + length > z0)
        streaks = tuple((x - x0, max(z, z0) - z0, min(z + length, z1) - max(z, z0)) for x, z, length in layout.STREAKS
                        if x0 <= x < x1 and z < z1 and z + length > z0)
        if not (oil or arcs or rings or bays or streaks):
            return None
        return textures.Features(oil, arcs, rings, bays, True, streaks)

    def _far_side(self) -> None:
        variants = self._apron_variants()[:2]
        x_a, x_b = layout.ROAD_X
        z_a, z_b = layout.KERB_FAR, 31.5
        count = int(round((x_b - x_a) / PATCH[0]))
        width = (x_b - x_a) / count
        for i in range(count):
            patch = build.grid_surface(x_a + i * width, x_a + (i + 1) * width, z_a, z_b, lambda x, z: 0.0, step=4.0, repeat=(width, z_b - z_a),
                                       mirror_u=bool(i % 2))
            self.nodes.append(build.static_shape(patch, variants[i % 2]))

    def _kerbs(self) -> None:
        kit = build.Kit()
        concrete, footing = self.materials['kerb'], self.materials['footing']
        x_a, x_b = layout.ROAD_X
        cuts = [x_a]
        for a, b in layout.DRIVEWAYS:
            cuts += [a, b]
        cuts.append(x_b)
        for k in range(0, len(cuts), 2):
            near = [(-0.30, 0.0), (-0.04, 0.0), (0.0, -0.04), (0.0, -0.13), (0.03, -0.162), (0.35, -0.165)]
            # no waiting: the kerb in front of the crossing carries a band of yellow paint
            spans = [(cuts[k], cuts[k + 1], concrete)]
            if cuts[k] < -20.0 < -8.0 < cuts[k + 1]:
                spans = [(cuts[k], -20.0, concrete), (-20.0, -8.0, self.materials['kerb_paint']), (-8.0, cuts[k + 1], concrete)]
            for a, b, look in spans:
                kit.add(look, build.profile_strip(near, a, b, layout.KERB_NEAR, repeat=(2.0, 2.0)))
            far = [(0.30, 0.0), (0.04, 0.0), (0.0, -0.04), (0.0, -0.13), (-0.03, -0.162), (-0.35, -0.165)]
            kit.add(concrete, build.profile_strip(far[::-1], cuts[k], cuts[k + 1], layout.KERB_FAR, repeat=(2.0, 2.0)))
        for a, b in layout.DRIVEWAYS:
            ramp = [(-0.30, 0.0), (0.0, 0.0), (0.45, -0.075), (0.9, -0.15), (1.3, -0.165)]
            kit.add(concrete, build.profile_strip(ramp, a, b, layout.KERB_NEAR, repeat=(2.0, 2.0)))
            for edge in (a, b):
                # the flared sides of a dropped kerb
                kit.add(footing, surfaces.moved(surfaces.block((0.08, 0.02, 1.4)), (edge, -0.01, layout.KERB_NEAR + 0.7)))
        self.nodes += kit.shapes()

    def _road(self) -> None:
        x_a, x_b = layout.ROAD_X
        count = int(round((x_b - x_a) / ROAD_PATCH))
        z0, z1 = layout.KERB_NEAR + 0.35, layout.KERB_FAR - 0.35
        steps = 12
        profile = [(d, layout.road_height(z0 + d)) for d in np.linspace(0.0, z1 - z0, steps + 1)]
        for index in range(count):
            x0 = x_a + index * ROAD_PATCH
            strip = build.profile_strip(profile, x0, x0 + ROAD_PATCH, z0, repeat=(ROAD_PATCH, z1 - z0))
            self.nodes.append(build.static_shape(strip, self._road_patch(index, x0)))

    def _plane(self) -> None:
        plane = build.grid_surface(-420.0, 420.0, -420.0, 420.0, lambda x, z: -0.32, step=210.0, repeat=(16.0, 16.0))
        self.nodes.append(build.static_shape(plane, self.materials['ground']))

    def _drains(self) -> None:
        kit = build.Kit()
        floors, bars, rails = drain_grate(-16.0, 16.0, 4.2)
        kit.add(self.materials['void'], *floors)
        kit.add(self.materials['galvanised'], *bars)
        kit.add(self.materials['steel_grey'], *rails)
        # a drain at the foot of the near kerb, taking the water that falls off the apron
        floors, bars, rails = drain_grate(-26.0, 26.0, layout.KERB_NEAR - 0.55, 0.3)
        kit.add(self.materials['void'], *floors)
        kit.add(self.materials['galvanised'], *bars)
        kit.add(self.materials['steel_grey'], *rails)
        self.nodes += kit.shapes()

    def _build(self) -> None:
        self._plane()
        self._apron()
        self._far_side()
        self._kerbs()
        self._road()
        self._drains()
