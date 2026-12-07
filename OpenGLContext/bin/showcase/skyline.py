"""The skyline: towers 300 to 800 metres out with their own lit window grids, neon crowns and aircraft lamps, and lower blocks nearer.

Each tower is a box whose four faces read one emissive picture of its windows: floors lit in runs, a few windows brighter, the
tint varying from tower to tower (:func:`~OpenGLContext.bin.showcase.textures.tower_windows`).  The window picture's brightness is
under the emissive-light threshold, so the towers are seen and light nothing.  The same ``seed`` makes the same skyline.  No GL.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np

from OpenGLContext.bin.showcase import build, textures
from OpenGLContext.bin.showcase.materials import DRY, emissive
from OpenGLContext.scenegraph import surfaces
from OpenGLContext.scenegraph.surfaces import Geometry

__all__ = ['Tower', 'plan_towers', 'tower_geometry', 'Skyline']

#: Neon colours a tower's crown or edges may take, linear.
CROWNS = ((0.1, 0.9, 0.5), (0.1, 0.75, 1.0), (1.0, 0.1, 0.55), (1.0, 0.45, 0.1), (0.7, 0.3, 1.0))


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
    """The nodes of the towers, the lower blocks and their lamps."""

    def __init__(self, materials: Any, detail: float = 1.0, seed: int = 2, count: int = 14, midrise: bool = True) -> None:
        self.m = materials
        self.towers = plan_towers(seed, count)
        self.nodes: list[Any] = []
        self._build(seed, detail)
        self._district(seed, detail, midrise=midrise)

    def _window_material(self, tower: Tower, detail: float) -> Any:
        from PIL import Image

        from OpenGLContext.scenegraph.imagedata import ImageDataTexture

        palettes = (((1.0, 0.78, 0.45), (1.0, 0.88, 0.7), (0.75, 0.85, 1.0)), ((1.0, 0.7, 0.4), (0.95, 0.95, 0.85), (1.0, 0.55, 0.3)),
                    ((0.8, 0.9, 1.0), (0.9, 0.95, 1.0), (1.0, 0.85, 0.6)))
        scale = max(3, int(round(8 * math.sqrt(detail))))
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

    def _build(self, seed: int, detail: float) -> None:
        rooftop = self.m['steel_dark']
        crown_kit = build.Kit()
        lamp = self.m.add('aircraft', emissive((1.0, 0.03, 0.02), 2.8))
        for tower in self.towers:
            base = 0.0
            tiers = self.tiers(tower)
            for number, tier in enumerate(tiers):
                sides, roof = tower_geometry(tier)
                self.nodes.append(build.static_shape(surfaces.moved(sides, (tier.x, base, tier.z)), self._window_material(tier, detail)))
                crown_kit.add(rooftop, surfaces.moved(roof, (tier.x, base, tier.z)))
                if number < len(tiers) - 1:
                    # a ledge where the next tier sets back
                    crown_kit.add(self.m['alu'], surfaces.moved(surfaces.block((tier.width + 1.0, 0.5, tier.depth + 1.0)), (tier.x, base + tier.height + 1.6, tier.z)))
                base += tier.height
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

    def _district(self, seed: int, detail: float, count: int = 150, midrise: bool = True) -> None:
        """Low blocks between the site and the towers, 70 to 330 m out, each a few floors with dim windows; blocks of one size share a picture."""
        from PIL import Image

        from OpenGLContext.scenegraph.imagedata import ImageDataTexture
        from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial

        rng = np.random.default_rng(seed + 100)
        looks: dict[tuple[int, int, int], Any] = {}
        merged: dict[tuple[int, int, int], list[Geometry]] = {}
        wall = self.m['wall_dark']
        roofs = []
        tanks = build.Kit()
        shopfronts = build.Kit()

        def add_block(x: float, z: float, width: float, floors: int, depth: float) -> None:
            key = (int(width), floors, 0)
            if key not in looks:
                columns = max(3, int(width / 2.2))
                picture = textures.tower_windows(columns, floors, 500 + hash(key) % 1000, size=(columns * 4, floors * 4), lit=0.3,
                                                 palette=((1.0, 0.75, 0.45), (1.0, 0.85, 0.65), (0.8, 0.88, 1.0)))
                looks[key] = PhysicalMaterial(baseColor=(0.02, 0.02, 0.025), metallic=0.0, roughness=0.3, emissiveColor=(1.0, 1.0, 1.0),
                                              emissiveStrength=1.6, emissiveTexture=ImageDataTexture(image=Image.fromarray(picture, 'RGB')), **DRY)
                merged[key] = []
            tower = Tower(x, z, width, depth, floors * 3.4, 1, floors, 0, None, 0)
            sides, roof = tower_geometry(tower)
            merged[key].append(surfaces.moved(sides, (x, 0.0, z)))
            roofs.append(surfaces.moved(roof, (x, 0.0, z)))
            if rng.random() < 0.3:
                # a water tank on a steel stand
                top = tower.height + 1.5
                for sx in (-0.8, 0.8):
                    for sz in (-0.8, 0.8):
                        tanks.add(self.m['steel_grey'], build.tube((x + sx, top, z + sz), (x + sx, top + 2.0, z + sz), 0.08, 6))
                tanks.add(self.m['wood'], surfaces.moved(surfaces.cylinder(1.3, 2.2, 14), (x, top + 3.1, z)))
                tanks.add(self.m['steel_dark'], surfaces.moved(surfaces.cylinder(1.35, 0.15, 14), (x, top + 4.25, z)))

        # a row of mid-rise buildings behind the station, with lit shopfronts at street level, so the skyline stands behind a town
        glows = [self.m.add('shop%d' % n, emissive(colour, 2.8)) for n, colour in enumerate(((1.0, 0.7, 0.4), (0.2, 0.8, 1.0), (1.0, 0.2, 0.6), (1.0, 0.9, 0.7)))]
        x = -92.0 if midrise else 92.0
        while x < 92.0:
            width = float(rng.choice((14.0, 16.0, 20.0)))
            floors = int(rng.choice((3, 4, 5)))
            add_block(x + width / 2.0, -92.0, width, floors, 16.0)
            front = -92.0 + 8.05
            for k in range(int(width // 4.2)):
                shopfronts.add(glows[int(rng.integers(len(glows)))], surfaces.moved(surfaces.block((3.2, 2.8, 0.2)), (x + 2.4 + 4.2 * k, 1.8, front)))
            x += width + float(rng.uniform(1.0, 4.0))
        placed = 0
        while placed < count:
            angle = rng.random() * 2.0 * math.pi
            distance = 130.0 + 220.0 * rng.random()
            x, z = math.sin(angle) * distance, -math.cos(angle) * distance
            if abs(x) < 105.0 and -42.0 < z < 46.0:
                continue
            add_block(x, z, float(rng.choice((14.0, 20.0, 28.0))), int(rng.choice((2, 3, 4, 6))), float(rng.choice((14.0, 22.0))))
            placed += 1
        self.nodes += tanks.shapes() + shopfronts.shapes()
        for key, parts in merged.items():
            self.nodes.append(build.static_shape(surfaces.merge(parts), looks[key]))
        self.nodes.append(build.static_shape(surfaces.merge(roofs), wall))
