"""oglc-weather-demo: a street and a petrol forecourt at dusk that goes from dry to wet to a storm.

Brick shopfronts with lit windows and a magenta neon sign on the left, a forecourt under a steel canopy with a red neon strip and
a lit price totem on the right, sodium lamps over the road, a parked car, and a skyline at the end of the street.  The road is
asphalt.  Walk with the arrow keys; the keys set the weather (``docs/weather.rst``):

``1``
    Dry.
``2``
    Wet: the surfaces are dark and glossy and puddles stand on the road, with no rain.
``3``
    Rain: a steady rain over wet ground, a light wind.
``4``
    Storm: heavy rain, a strong wind and the road under water.

The weather eases from one state to the next in :data:`EASE` seconds.  The window is an ``api='vulkan'`` context with the
``weather`` option on, and the traced shadows and reflections, which put the lamps and the signs in the road.  The command line
sets the starting weather and turns the ray options off.
"""
from __future__ import annotations

import logging
import math
import sys
from typing import Any, ClassVar, NamedTuple, Optional

import numpy as np

from OpenGLContext.scenegraph import basenodes, surfaces
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.scenegraph.weather import Weather

log = logging.getLogger(__name__)

__all__ = ['EASE', 'STATES', 'Forecast', 'Street', 'WeatherDemo', 'arguments', 'main']

#: Seconds the weather takes to move from one state to the next.
EASE = 4.0


class Forecast(NamedTuple):
    """The fields of a ``Weather`` node for one state of the demo."""

    wetness: float
    puddles: float
    rainIntensity: float
    windSpeed: float


#: The states the keys choose, by name.
STATES: dict[str, Forecast] = {
    'dry': Forecast(0.0, 0.0, 0.0, 0.0),
    'wet': Forecast(0.85, 0.35, 0.0, 0.0),
    'rain': Forecast(0.95, 0.6, 0.5, 2.5),
    'storm': Forecast(1.0, 0.9, 1.0, 9.0),
}

#: The key that chooses each state.
KEYS: dict[str, str] = {'1': 'dry', '2': 'wet', '3': 'rain', '4': 'storm'}

#: The street's half width and the length of it drawn, in metres; the road runs along -z from the viewer.
HALF_ROAD, LENGTH = 6.0, 90.0

#: Colours of the neon, linear, and the strength their glow is given.
MAGENTA, CYAN, RED, SODIUM = (1.0, 0.08, 0.55), (0.1, 0.8, 1.0), (1.0, 0.04, 0.03), (1.0, 0.55, 0.2)
NEON_STRENGTH = 14.0

#: The metres a facade's window picture covers, which is 8 windows across; the same for a skyline tower's, which is 24.
WINDOW_REPEAT, SKYLINE_REPEAT = 14.4, 45.6


def asphalt(size: int = 256, seed: int = 21) -> surfaces.Maps:
    """Road surface: a dark base with a speckle of pale stone chips and a rough, fine relief."""
    chips = surfaces.fbm(size, 48, seed, octaves=3)
    wear = surfaces.fbm(size, 5, seed + 2, octaves=3)
    grains = np.random.default_rng(seed).random((size, size))
    stones = (grains > 0.965).astype(float)
    shade = 0.055 + 0.04 * chips + 0.035 * wear + 0.16 * stones
    base = np.clip(shade[..., None] * np.array([1.0, 1.0, 1.06]), 0.0, 1.0)
    return surfaces.Maps(base, np.clip(0.86 + 0.1 * chips - 0.12 * stones, 0.0, 1.0), np.zeros((size, size)),
                         np.clip(0.4 + 0.35 * chips + 0.2 * stones, 0.0, 1.0))


def concrete(size: int = 256, seed: int = 31) -> surfaces.Maps:
    """Forecourt concrete: pale, mottled, with fine pitting."""
    mottle = surfaces.fbm(size, 7, seed)
    pits = surfaces.fbm(size, 64, seed + 1, octaves=2)
    base = np.asarray((0.30, 0.30, 0.29)) * (0.8 + 0.3 * mottle + 0.1 * pits)[..., None]
    return surfaces.Maps(np.clip(base, 0.0, 1.0), np.clip(0.74 + 0.15 * pits, 0.0, 1.0), np.zeros((size, size)),
                         np.clip(0.4 + 0.3 * pits, 0.0, 1.0))


def lit_windows(width: int = 8, height: int = 6, size: int = 128, seed: int = 5) -> np.ndarray:
    """A facade's emissive map: a grid of windows, some lit warm and some dark, as an (size, size, 3) array of 0 to 255."""
    rng = np.random.default_rng(seed)
    picture = np.zeros((size, size, 3), np.uint8)
    cell_x, cell_y = size // width, size // height
    for row in range(height):
        for column in range(width):
            if rng.random() < 0.45:
                tint = np.array([1.0, 0.72 + 0.15 * rng.random(), 0.35 + 0.25 * rng.random()]) * (0.55 + 0.45 * rng.random())
                x0, y0 = column * cell_x + cell_x // 5, row * cell_y + cell_y // 4
                picture[y0:y0 + cell_y * 3 // 5, x0:x0 + cell_x * 3 // 5] = (tint * 255).astype(np.uint8)
    return picture


def emissive(colour: tuple[float, float, float], strength: float = NEON_STRENGTH) -> PhysicalMaterial:
    """A glowing material that the weather leaves dry: neon is not wet."""
    return PhysicalMaterial(baseColor=(0.0, 0.0, 0.0), metallic=0.0, roughness=0.5, emissiveColor=colour,
                            emissiveStrength=strength, wettable=False)


class Street:
    """The street's scenery and lights; no GL.  :attr:`children` is the scene and :attr:`weather` its ``Weather``."""

    def __init__(self) -> None:
        from PIL import Image  # noqa: PLC0415 the demo makes its textures with PIL

        from OpenGLContext.scenegraph.imagedata import ImageDataTexture  # noqa: PLC0415 kept with its use

        self._image, self._texture = Image, ImageDataTexture
        self.weather = Weather(clock=0.0)
        self.materials: dict[str, Any] = self._materials()
        self.children: list[Any] = self._build()

    # -- materials ------------------------------------------------------------------------------------
    def _materials(self) -> dict[str, Any]:
        paint = lambda colour, roughness: PhysicalMaterial(baseColor=colour, metallic=0.0, roughness=roughness)  # noqa: E731 a short constructor
        return {
            'road': surfaces.pbr_material(asphalt(), relief=1.5),
            'paving': surfaces.pbr_material(surfaces.tiles(256, count=4, colour=(0.2, 0.2, 0.21), grout=(0.1, 0.1, 0.1), glaze=0.4)),
            'kerb': surfaces.pbr_material(surfaces.sandstone(256, colour=(0.45, 0.43, 0.4))),
            'concrete': surfaces.pbr_material(concrete()),
            'brick': surfaces.pbr_material(surfaces.brick(256, courses=8, bricks=4, colour=(0.3, 0.1, 0.055))),
            'brick_dark': surfaces.pbr_material(surfaces.brick(256, courses=8, bricks=4, colour=(0.12, 0.09, 0.08))),
            'plaster': surfaces.pbr_material(surfaces.plaster(256, colour=(0.45, 0.42, 0.36))),
            'wood': surfaces.pbr_material(surfaces.wood(256, colour=(0.32, 0.18, 0.08))),
            'steel': surfaces.pbr_material(surfaces.brushed_metal(256), roughness=0.9),
            'roof': PhysicalMaterial(baseColor=(0.55, 0.57, 0.6), metallic=0.8, roughness=0.35),
            'car': PhysicalMaterial(baseColor=(0.04, 0.09, 0.3), metallic=0.9, roughness=0.18, clearcoat=1.0, clearcoatRoughness=0.03),
            'glass': PhysicalMaterial(baseColor=(0.02, 0.025, 0.03), metallic=0.0, roughness=0.04),
            'rubber': paint((0.015, 0.015, 0.015), 0.85),
            'paint': paint((0.75, 0.75, 0.7), 0.55),
            'dark': paint((0.02, 0.022, 0.025), 0.6),
            'magenta': emissive(MAGENTA),
            'cyan': emissive(CYAN),
            'red': emissive(RED, 22.0),
            'headlamp': emissive((1.0, 0.85, 0.6), 9.0),
            'lamp': emissive(SODIUM, 10.0),
            'sign': PhysicalMaterial(baseColor=(0.02, 0.02, 0.02), metallic=0.0, roughness=0.5, emissiveColor=(1.0, 0.9, 0.7),
                                     emissiveStrength=2.0, wettable=False),
            'windows': PhysicalMaterial(baseColor=(0.01, 0.012, 0.015), metallic=0.0, roughness=0.08, emissiveColor=(1.0, 1.0, 1.0),
                                        emissiveStrength=6.0, emissiveTexture=self._texture(image=self._image.fromarray(lit_windows(), 'RGB')),
                                        wettable=False),
            'skyline': PhysicalMaterial(baseColor=(0.02, 0.02, 0.03), metallic=0.0, roughness=0.5, emissiveColor=(1.0, 1.0, 1.0),
                                        emissiveStrength=1.5, emissiveTexture=self._texture(image=self._image.fromarray(lit_windows(24, 18, 192, 9), 'RGB')),
                                        wettable=False),
        }

    # -- the scene ------------------------------------------------------------------------------------
    def _slab(self, name: str, size: tuple[float, float, float], at: tuple[float, float, float], repeat: float = 1.0) -> Any:
        return surfaces.shape(surfaces.block(size, repeat), self.materials[name], translation=at)

    def _ground(self) -> list[Any]:
        half = LENGTH / 2.0
        road = surfaces.shape(surfaces.panel(2 * HALF_ROAD, LENGTH, repeat=1.6), self.materials['road'],
                              translation=(0.0, 0.0, 16.0 - half), rotation=(1.0, 0.0, 0.0, -math.pi / 2))
        parts = [road,
                 self._slab('paving', (6.0, 0.16, LENGTH), (-HALF_ROAD - 3.0, 0.08, 16.0 - half), 1.2),
                 self._slab('kerb', (0.3, 0.2, LENGTH), (-HALF_ROAD - 0.15, 0.1, 16.0 - half), 0.8),
                 self._slab('concrete', (9.0, 0.16, 30.0), (HALF_ROAD + 4.5, 0.08, -9.0), 1.5),
                 self._slab('kerb', (0.3, 0.2, 30.0), (HALF_ROAD + 0.15, 0.1, -9.0), 0.8),
                 self._slab('paving', (6.0, 0.16, 38.0), (HALF_ROAD + 3.0, 0.08, -43.0), 1.2),
                 self._slab('paving', (6.0, 0.16, 14.0), (HALF_ROAD + 3.0, 0.08, 9.0), 1.2)]
        for z in np.arange(12.0, 16.0 - LENGTH, -6.0):
            parts.append(self._slab('paint', (0.16, 0.012, 2.8), (0.0, 0.006, float(z)), 1.0))
        return parts

    def _facade(self, x: float, z: float, width: float, height: float, depth: float, material: str, side: int) -> list[Any]:
        """A building whose street face is at ``x``: ``side`` is -1 on the left of the street, 1 on its right."""
        centre = x + side * depth / 2.0
        body = self._slab(material, (depth, height, width), (centre, height / 2.0, z), 0.4)
        face = surfaces.shape(surfaces.panel(width - 0.4, height - 0.4, repeat=WINDOW_REPEAT), self.materials['windows'],
                              translation=(x - side * 0.02, height / 2.0, z), rotation=(0.0, 1.0, 0.0, side * math.pi / 2))
        return [body, face]

    def _buildings(self) -> list[Any]:
        edge = HALF_ROAD + 6.0
        left = []
        for z, width, height, material in ((8.0, 14.0, 9.0, 'brick'), (-6.0, 12.0, 7.5, 'brick_dark'), (-22.0, 18.0, 11.0, 'brick'),
                                           (-44.0, 24.0, 8.0, 'plaster'), (-70.0, 26.0, 14.0, 'brick_dark')):
            left += self._facade(-edge, z, width, height, 10.0, material, -1)
        right = []
        for z, width, height, material in ((-34.0, 16.0, 10.0, 'plaster'), (-58.0, 24.0, 12.0, 'brick'), (-80.0, 24.0, 16.0, 'brick_dark')):
            right += self._facade(edge, z, width, height, 10.0, material, 1)
        skyline = [surfaces.shape(surfaces.panel(30.0, 46.0, repeat=SKYLINE_REPEAT), self.materials['skyline'],
                                  translation=(float(x), 23.0, -LENGTH - 4.0 - abs(float(x)) * 0.2)) for x in (-30.0, 5.0, 38.0)]
        return left + right + skyline

    def _shop(self) -> list[Any]:
        """The shopfront on the left: a lit window, an awning, its sign and a bench."""
        x = -HALF_ROAD - 6.0
        z = -6.0
        sign = surfaces.shape(surfaces.block((0.3, 0.7, 5.0)), self.materials['sign'], translation=(x + 0.2, 4.2, z))
        frame_top = surfaces.shape(surfaces.block((0.12, 0.09, 5.4)), self.materials['magenta'], translation=(x + 0.5, 4.7, z))
        frame_low = surfaces.shape(surfaces.block((0.12, 0.09, 5.4)), self.materials['magenta'], translation=(x + 0.5, 3.7, z))
        glow = surfaces.shape(surfaces.block((0.08, 0.5, 4.4)), self.materials['cyan'], translation=(x + 0.5, 4.2, z))
        door = surfaces.shape(surfaces.panel(3.6, 2.4), self.materials['windows'], translation=(x + 0.03, 1.4, z + 0.0),
                              rotation=(0.0, 1.0, 0.0, -math.pi / 2))
        awning = surfaces.shape(surfaces.block((1.6, 0.08, 5.6)), self.materials['roof'], translation=(x + 0.9, 3.0, z),
                                rotation=(0.0, 0.0, 1.0, -0.2))
        bench = [self._slab('wood', (0.5, 0.06, 1.6), (x + 0.9, 0.5, z + 1.8), 0.4),
                 self._slab('wood', (0.06, 0.45, 1.6), (x + 0.7, 0.75, z + 1.8), 0.4)]
        crates = [self._slab('wood', (0.7, 0.7, 0.7), (x + 1.0, 0.35, z - 2.2), 0.35),
                  surfaces.shape(surfaces.block((0.6, 0.6, 0.6), 0.35), self.materials['wood'], translation=(x + 1.1, 1.0, z - 2.25),
                                 rotation=(0.0, 1.0, 0.0, 0.4))]
        return [sign, frame_top, frame_low, glow, door, awning, *bench, *crates]

    def _forecourt(self) -> list[Any]:
        """The canopy over the right of the road: steel columns, a roof, a red neon strip along its street edge and a lit price totem."""
        x0, x1, z0, z1, top = HALF_ROAD + 1.2, HALF_ROAD + 9.0, -5.0, -23.0, 5.2
        parts: list[Any] = [surfaces.shape(surfaces.block((x1 - x0, 0.45, z0 - z1)), self.materials['roof'],
                                           translation=((x0 + x1) / 2.0, top, (z0 + z1) / 2.0))]
        for x in (x0 + 0.8, x1 - 0.8):
            for z in (z0 - 1.5, z1 + 1.5):
                parts.append(surfaces.shape(surfaces.block((0.4, top, 0.4), 0.5, chamfer=0.05), self.materials['steel'], translation=(x, top / 2.0, z)))
        parts.append(surfaces.shape(surfaces.block((0.1, 0.16, z0 - z1 + 0.2)), self.materials['red'], translation=(x0 - 0.02, top - 0.18, (z0 + z1) / 2.0)))
        for z in (-8.0, -14.0, -20.0):
            parts.append(surfaces.shape(surfaces.block((1.2, 0.05, 0.4)), self.materials['headlamp'], translation=((x0 + x1) / 2.0 + 1.0, top - 0.25, z)))
        # Pumps: a squat body, a dark face and a lit display, three islands' worth in a row.
        for z in (-9.0, -14.0, -19.0):
            parts.append(self._slab('plaster', (0.7, 0.2, 2.6), ((x0 + x1) / 2.0 + 1.0, 0.18, z), 0.5))
            parts.append(surfaces.shape(surfaces.block((0.5, 1.5, 0.5), 0.5), self.materials['car'], translation=((x0 + x1) / 2.0 + 1.0, 0.95, z)))
            parts.append(surfaces.shape(surfaces.block((0.52, 0.3, 0.06)), self.materials['sign'], translation=((x0 + x1) / 2.0 + 1.0 - 0.27, 1.5, z - 0.0),
                                        rotation=(0.0, 1.0, 0.0, 1.5708)))
        totem = [surfaces.shape(surfaces.block((0.3, 6.5, 0.3), 0.5), self.materials['steel'], translation=(HALF_ROAD + 1.8, 3.25, -3.5)),
                 surfaces.shape(surfaces.block((0.3, 2.4, 1.8)), self.materials['sign'], translation=(HALF_ROAD + 1.8, 6.4, -3.5)),
                 surfaces.shape(surfaces.block((0.34, 0.5, 1.5)), self.materials['red'], translation=(HALF_ROAD + 1.8, 7.2, -3.5)),
                 surfaces.shape(surfaces.block((0.34, 0.35, 1.5)), self.materials['cyan'], translation=(HALF_ROAD + 1.8, 6.4, -3.5)),
                 surfaces.shape(surfaces.block((0.34, 0.35, 1.5)), self.materials['magenta'], translation=(HALF_ROAD + 1.8, 5.7, -3.5))]
        return parts + totem

    def _lamp_post(self, x: float, z: float, side: int) -> list[Any]:
        arm = surfaces.shape(surfaces.block((1.6, 0.1, 0.1)), self.materials['steel'], translation=(x - side * 0.8, 7.4, z))
        pole = surfaces.shape(surfaces.block((0.18, 7.4, 0.18), 0.5, chamfer=0.03), self.materials['steel'], translation=(x, 3.7, z))
        head = surfaces.shape(surfaces.block((0.7, 0.14, 0.3)), self.materials['lamp'], translation=(x - side * 1.5, 7.3, z))
        return [pole, arm, head]

    def _car(self, x: float, z: float) -> list[Any]:
        """A parked car seen from behind: body, cabin, glass, wheels and red tail lamps."""
        body = surfaces.shape(surfaces.block((1.85, 0.62, 4.4), 1.0, chamfer=0.12), self.materials['car'], translation=(x, 0.62, z))
        cabin = surfaces.shape(surfaces.block((1.6, 0.5, 2.2), 1.0, chamfer=0.25), self.materials['car'], translation=(x, 1.18, z + 0.2))
        glass = surfaces.shape(surfaces.block((1.62, 0.36, 2.0), 1.0, chamfer=0.3), self.materials['glass'], translation=(x, 1.2, z + 0.2))
        parts = [body, cabin, glass]
        for dx in (-0.8, 0.8):
            for dz in (-1.4, 1.4):
                parts.append(surfaces.shape(surfaces.cylinder(0.33, 0.24, 16), self.materials['rubber'], translation=(x + dx, 0.33, z + dz),
                                            rotation=(0.0, 0.0, 1.0, math.pi / 2)))
            parts.append(surfaces.shape(surfaces.block((0.4, 0.14, 0.05)), self.materials['red'], translation=(x + dx * 0.95, 0.78, z + 2.21)))
            parts.append(surfaces.shape(surfaces.block((0.4, 0.14, 0.05)), self.materials['headlamp'], translation=(x + dx * 0.95, 0.74, z - 2.21)))
        return parts

    def _lights(self) -> list[Any]:
        """Eight lights: two sodium lamps, the magenta and cyan of the shop sign, the canopy's red and white, a light from the shop and the dusk sky."""
        light = lambda at, colour, intensity, radius: basenodes.PointLight(  # noqa: E731 a short constructor
            location=at, color=colour, intensity=intensity, radius=radius, attenuation=(1.0, 0.0, 0.06))
        return [light((-HALF_ROAD + 0.6, 7.0, 2.0), SODIUM, 14.0, 30.0),
                light((HALF_ROAD - 0.6, 7.0, -28.0), SODIUM, 14.0, 30.0),
                light((-HALF_ROAD - 5.0, 4.2, -6.0), MAGENTA, 8.0, 18.0),
                light((-HALF_ROAD - 4.0, 3.5, -2.0), CYAN, 5.0, 14.0),
                light((HALF_ROAD + 1.0, 5.0, -14.0), RED, 12.0, 20.0),
                light((HALF_ROAD + 5.0, 4.6, -14.0), (1.0, 0.92, 0.75), 9.0, 16.0),
                light((-HALF_ROAD - 3.0, 2.2, -6.0), (1.0, 0.7, 0.4), 4.0, 10.0),
                basenodes.DirectionalLight(direction=(0.3, -1.0, -0.5), color=(0.35, 0.4, 0.8), intensity=0.25)]

    def _build(self) -> list[Any]:
        scene = [basenodes.Viewpoint(position=(2.5, 1.7, 12.0), orientation=(1.0, 0.0, 0.0, -0.04), description='Street'),
                 basenodes.NavigationInfo(headlight=False, type=['WALK'], speed=3.0),
                 basenodes.Background(skyColor=[(0.015, 0.02, 0.06), (0.07, 0.05, 0.13), (0.42, 0.18, 0.16)], skyAngle=[1.2, 1.5708],
                                      groundColor=[(0.02, 0.02, 0.03), (0.04, 0.03, 0.04)], groundAngle=[1.5]),
                 self.weather]
        scene += self._lights()
        scene += self._ground() + self._buildings() + self._shop() + self._forecourt()
        scene += self._lamp_post(-HALF_ROAD + 0.1, 2.0, -1) + self._lamp_post(HALF_ROAD - 0.1, -28.0, 1)
        scene += self._car(-2.6, -7.0)
        return scene


class WeatherDemo:
    """The street and the weather the keys choose, eased from state to state; no GL."""

    #: The keys :meth:`press` answers, and what each does.
    KEYS: ClassVar[dict[str, str]] = {key: 'the weather: %s' % name for key, name in KEYS.items()}

    def __init__(self, start: str = 'dry') -> None:
        self.street = Street()
        self.children = self.street.children
        self.weather = self.street.weather
        self.state = start
        self._now = STATES[start]._asdict()
        self.settle()

    def settle(self) -> None:
        """Put the weather at its state at once."""
        self._now = dict(STATES[self.state]._asdict())
        self._apply()

    def _apply(self) -> None:
        for name, value in self._now.items():
            setattr(self.weather, name, float(value))

    def press(self, key: str) -> str:
        """Choose the state ``key`` names; a line saying which, or an empty one for a key the demo does not use."""
        name = KEYS.get(key)
        if name is None:
            return ''
        self.state = name
        return 'weather: %s' % name

    def step(self, seconds: float) -> bool:
        """Move the weather toward its state over ``seconds``; whether it moved."""
        share = 1.0 - math.exp(-3.0 * max(seconds, 0.0) / EASE)
        moved = False
        for name, value in STATES[self.state]._asdict().items():
            here = float(self._now[name])
            if here == value:
                continue
            self._now[name] = float(value) if abs(value - here) < 1e-3 else here + (value - here) * share
            moved = True
        if moved:
            self._apply()
        return moved

    @classmethod
    def help(cls) -> str:
        """The keys, one to a line."""
        return '\n'.join('  %s -- %s' % item for item in cls.KEYS.items())


def build_parser() -> Any:
    """The command line of ``oglc-weather-demo``."""
    import argparse  # noqa: PLC0415 only the command parses arguments

    parser = argparse.ArgumentParser(
        prog='oglc-weather-demo', description=(__doc__ or '').split('\n\n')[0],
        epilog='keys:\n' + WeatherDemo.help(), formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--weather', choices=tuple(STATES), default='wet', help='the weather to start with')
    parser.add_argument('--no-rays', action='store_true', help='draw without the traced shadows, reflections and occlusion')
    parser.add_argument('--size', default='1280x720', metavar='WxH', help='the window size')
    parser.add_argument('--render-scale', type=float, default=1.0, metavar='SCALE',
                        help='the fraction of the window drawn and then upscaled, 0.5 to 1.0')
    parser.add_argument('--api', choices=('vulkan', 'webgpu'), default='vulkan', help='the graphics API; the weather is drawn by these two')
    return parser


def arguments(argv: Optional[list[str]] = None) -> Any:
    """The command line, parsed."""
    return build_parser().parse_args(argv)


def definition_fields(options: Any) -> dict[str, Any]:
    """The context definition's fields for the parsed ``options``."""
    fields: dict[str, Any] = dict(weather=True, bloom=True, ibl='analytic', iblIntensity=0.12, renderScale=options.render_scale,
                                  temporalAA='taau' if options.render_scale < 1.0 else 'taa', ambientOcclusion='gtao')
    if not options.no_rays:
        fields.update(rayTracedShadows=True, rayTracedReflections=True, rayTracedOcclusion=True)
    return fields


def main(argv: Optional[list[str]] = None) -> int:
    """Open the street in a window; ``--help`` prints the keys and exits."""
    options = arguments(argv)
    from OpenGLContext import apioption
    from OpenGLContext.context import Context as BaseContext
    from OpenGLContext.contextdefinition import ContextDefinition
    from OpenGLContext.events import systemtime

    width, height = (int(part) for part in options.size.lower().split('x'))

    class DemoContext(BaseContext):
        renderer = 'pbr'

        def OnInit(self) -> None:
            self.demo = WeatherDemo(options.weather)
            self.sg = basenodes.sceneGraph(children=self.demo.children)
            self._last = systemtime.systemTime()
            for key in WeatherDemo.KEYS:
                self.addEventHandler('keypress', name=key, function=self.OnKey)
            print('oglc-weather-demo\n' + WeatherDemo.help())

        def OnKey(self, event: Any) -> None:
            said = self.demo.press(event.name)
            if said:
                print(said)

        def OnIdle(self, *_arguments: Any) -> int:
            now = systemtime.systemTime()
            if self.demo.step(now - self._last):
                self.triggerRedraw(True)
            self._last = now
            return 0

    logging.basicConfig(level=logging.INFO)
    apioption.apply_api(options.api)
    DemoContext.ContextMainLoop(definition=ContextDefinition(
        title='OpenGLContext weather', size=(width, height), **definition_fields(options),
        **apioption.definition_fields(options.api)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
