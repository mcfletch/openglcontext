"""The alley ``oglc-gi-demo`` lights with neon; no GL, and no lights of its own.

A service alley 3.4 metres wide and 27 long between two white plaster walls, built from
:mod:`OpenGLContext.scenegraph.surfaces`: wet stone setts with puddles in them, a brick plinth
along each wall, wooden doors and crates, a rolled steel shutter, brushed steel pipes, a fire escape
and a green dumpster. The only light in it comes from surfaces that glow:

* a magenta neon strip along the left wall and a cyan one, higher, along the right;
* an orange blade sign across the left wall and a green cross on the right;
* a lit shop window, and a warm doorway at the far end that opens on a street.

None of those is a light of the scene. What they light is lit by the rays of ``rayTracedGI``, so the
white walls, the stone and the crates take the colour of the strip nearest them, and the puddles
(``rayTracedReflections``) show the strips themselves. A faint moon is the one light, and it hardly
reaches the ground.

Coordinates are metres, y up, the alley's floor at y = 0 and the camera's end at +z.
"""
from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

from OpenGLContext.scenegraph import basenodes, surfaces
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial

__all__ = ['WIDTH', 'LENGTH', 'HEIGHT', 'END', 'EYE', 'NEON', 'Finishes', 'Alley', 'neon']

#: The alley's width between its walls, the length of its floor, and the height of the buildings, in metres.
WIDTH, LENGTH, HEIGHT = 3.4, 27.0, 11.0
#: The z of the far end's wall, and where the camera starts: x, y and z.
END = -22.0
EYE = (0.25, 1.65, 4.5)
#: The neon colours, linear, and how bright each glows: the emissive strength a surface of that colour has.
NEON = {
    'magenta': ((1.0, 0.04, 0.55), 9.0),
    'cyan': ((0.03, 0.75, 1.0), 9.0),
    'orange': ((1.0, 0.22, 0.03), 10.0),
    'green': ((0.05, 1.0, 0.18), 9.0),
    'window': ((1.0, 0.72, 0.42), 3.5),
    'doorway': ((1.0, 0.78, 0.5), 5.0),
}

_UP = (0.0, 1.0, 0.0, 0.0)


def neon(colour: str) -> PhysicalMaterial:
    """A glowing surface of a colour of :data:`NEON`: a dark tube whose emission is the colour."""
    rgb, strength = NEON[colour]
    return PhysicalMaterial(baseColor=(0.03, 0.03, 0.03), metallic=0.0, roughness=0.35, emissiveColor=rgb, emissiveStrength=strength)


class Finishes:
    """The alley's materials, made once."""

    def __init__(self) -> None:
        self.setts = surfaces.pbr_material(
            surfaces.tiles(256, count=6, colour=(0.20, 0.205, 0.22), grout=(0.07, 0.07, 0.075), glaze=0.16, spread=0.25, seed=31),
            relief=3.0, roughness=0.8)
        self.puddle = PhysicalMaterial(baseColor=(0.02, 0.02, 0.025), metallic=0.0, roughness=0.04)
        self.plaster = surfaces.pbr_material(surfaces.plaster(256, colour=(0.86, 0.85, 0.82), seed=41), relief=0.6)
        self.plaster_far = surfaces.pbr_material(surfaces.plaster(256, colour=(0.84, 0.85, 0.87), seed=42), relief=0.6)
        self.brick = surfaces.pbr_material(surfaces.brick(256, colour=(0.34, 0.12, 0.07)))
        self.wood = surfaces.pbr_material(surfaces.wood(256, colour=(0.45, 0.28, 0.14), rings=7, seed=43))
        self.crate = surfaces.pbr_material(surfaces.wood(256, colour=(0.52, 0.36, 0.2), rings=5, seed=44))
        self.steel = surfaces.pbr_material(surfaces.brushed_metal(256, surfaces.STEEL, 0.32, seed=45))
        self.dark_steel = surfaces.pbr_material(surfaces.brushed_metal(256, (0.18, 0.19, 0.2), 0.4, seed=46))
        self.shutter = surfaces.pbr_material(surfaces.knurled(256, (0.55, 0.56, 0.57), count=16))
        self.dumpster = surfaces.pbr_material(surfaces.brushed_metal(256, (0.10, 0.36, 0.2), 0.45, seed=47))
        self.brass = surfaces.pbr_material(surfaces.brushed_metal(128, surfaces.BRONZE, 0.3, seed=48))
        self.neon = {name: neon(name) for name in NEON}


def _put(geometry: surfaces.Geometry, material: Any, at: Sequence[float], rotation: Sequence[float] = _UP) -> Any:
    return surfaces.shape(geometry, material, at, rotation)


def _block(size: Sequence[float], at: Sequence[float], material: Any, repeat: float = 1.0) -> Any:
    return _put(surfaces.block(size, repeat), material, at)


class Alley:
    """The alley's scene: :attr:`children`, and the nodes the demo asks about."""

    def __init__(self) -> None:
        self.finish = Finishes()
        self.children: list[Any] = self._build()

    def _build(self) -> list[Any]:
        half = WIDTH / 2.0
        centre = END + (LENGTH - 5.0) / 2.0
        return [
            basenodes.Viewpoint(position=EYE, description='alley'),
            basenodes.NavigationInfo(headlight=False, speed=2.0),
            basenodes.Background(skyColor=[(0.012, 0.016, 0.035)]),
            basenodes.DirectionalLight(direction=(0.25, -1.0, -0.35), intensity=0.12, color=(0.55, 0.65, 1.0)),
            *self._shell(half, centre),
            *self._ground(half, centre),
            *self._neon(half),
            *self._furniture(half),
        ]

    def _shell(self, half: float, centre: float) -> list[Any]:
        f = self.finish
        depth = 6.0
        parts = [
            _block((depth, HEIGHT, LENGTH), (-half - depth / 2.0, HEIGHT / 2.0, centre), f.plaster, 2.0),
            _block((depth, HEIGHT, LENGTH), (half + depth / 2.0, HEIGHT / 2.0, centre), f.plaster_far, 2.0),
            _block((WIDTH + 2 * depth, HEIGHT, 0.6), (0.0, HEIGHT / 2.0, END - 0.3), f.brick, 1.2),
        ]
        # A brick plinth along each wall, proud of the plaster.
        for side in (-1.0, 1.0):
            parts.append(_block((0.08, 1.25, LENGTH), (side * (half - 0.04), 0.625, centre), f.brick, 1.2))
        return parts

    def _ground(self, half: float, centre: float) -> list[Any]:
        f = self.finish
        floor = _block((WIDTH + 2.0, 0.3, LENGTH), (0.0, -0.15, centre), f.setts, 1.6)
        puddles = [_put(surfaces.block((w, 0.012, d), 1.0), f.puddle, (x, 0.006, z))
                   for x, z, w, d in ((-0.35, -6.0, 1.3, 2.6), (0.45, -12.5, 1.1, 3.2), (-0.1, -17.5, 1.5, 2.2), (0.5, -1.5, 0.9, 1.6))]
        return [floor, *puddles]

    def _neon(self, half: float) -> list[Any]:
        f = self.finish
        n = f.neon
        left, right = -half + 0.035, half - 0.035
        parts = [
            # The strips, on rails that hold them off the plaster.
            _block((0.03, 0.12, 14.2), (-half + 0.015, 3.1, -9.0), f.dark_steel),
            _block((0.05, 0.07, 14.0), (left + 0.02, 3.1, -9.0), n['magenta']),
            _block((0.03, 0.12, 16.2), (half - 0.015, 3.9, -11.5), f.dark_steel),
            _block((0.05, 0.07, 16.0), (right - 0.02, 3.9, -11.5), n['cyan']),
            # A blade sign across the left wall, lit on both faces.
            _block((0.45, 1.9, 0.1), (-half + 0.225, 4.6, -5.2), f.dark_steel),
            _block((0.36, 1.55, 0.02), (-half + 0.23, 4.6, -5.14), n['orange']),
            _block((0.36, 1.55, 0.02), (-half + 0.23, 4.6, -5.26), n['orange']),
            # A cross on the right wall.
            _block((0.06, 0.34, 1.0), (half - 0.08, 3.0, -7.4), n['green']),
            _block((0.06, 1.0, 0.34), (half - 0.08, 3.0, -7.4), n['green']),
            # A shop window, and the doorway at the far end.
            _block((0.05, 1.5, 2.4), (-half + 0.03, 1.9, -14.0), n['window']),
            _block((2.0, 3.2, 0.05), (0.0, 1.6, END + 0.03), n['doorway']),
        ]
        # Frames of dark steel round the lit panels.
        parts += [_block((0.07, 1.62, 0.08), (-half + 0.03, 1.9, z), f.dark_steel) for z in (-15.24, -12.76)]
        parts += [_block((0.07, 0.08, 2.56), (-half + 0.03, y, -14.0), f.dark_steel) for y in (1.14, 2.66)]
        return parts

    def _furniture(self, half: float) -> list[Any]:
        f = self.finish
        crates = [_block((0.7, 0.7, 0.7), (-half + 0.45, 0.35, -3.2), f.crate, 0.7),
                  _block((0.7, 0.7, 0.7), (-half + 0.45, 0.35, -3.95), f.crate, 0.7),
                  _put(surfaces.block((0.6, 0.6, 0.6), 0.6), f.crate, (-half + 0.5, 1.0, -3.5), (0.0, 1.0, 0.0, 0.5))]
        door = [
            _block((0.08, 2.35, 1.3), (half - 0.04, 1.175, -3.0), f.steel),
            _block((0.1, 2.2, 1.1), (half - 0.05, 1.1, -3.0), f.wood, 1.1),
            _block((0.12, 0.05, 0.14), (half - 0.08, 1.05, -2.6), f.brass),
        ]
        shutter = [_block((0.1, 2.5, 2.6), (-half + 0.05, 1.25, -18.0), f.shutter, 0.5)]
        dumpster = [
            _block((1.1, 1.0, 1.9), (half - 0.65, 0.55, -9.4), f.dumpster, 1.0),
            _put(surfaces.block((1.14, 0.06, 1.0), 1.0), f.dumpster, (half - 0.65, 1.12, -8.8), (1.0, 0.0, 0.0, -0.35)),
        ]
        pipes = [
            _put(surfaces.cylinder(0.07, HEIGHT, 12, repeat=0.5), f.steel, (half - 0.12, HEIGHT / 2.0, -4.6)),
            _put(surfaces.cylinder(0.05, 13.0, 10, repeat=0.5), f.dark_steel, (-half + 0.1, 2.0, -11.0), (1.0, 0.0, 0.0, math.pi / 2)),
        ]
        escape = [_block((1.1, 0.06, 5.0), (-half + 0.55, 6.0, -9.0), f.dark_steel, 0.5)]
        escape += [_block((0.05, 1.0, 0.05), (-half + 1.07, 6.5, z), f.dark_steel) for z in (-6.5, -7.5, -8.5, -9.5, -10.5, -11.5)]
        escape.append(_block((0.05, 0.05, 5.0), (-half + 1.07, 7.0, -9.0), f.dark_steel))
        return crates + door + shutter + dumpster + pipes + escape
