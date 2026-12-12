"""The garden scene: a sunlit park on a river bend in the afternoon, drawn with traced shadows, traced bounce light and a swaying canopy.  No GL.

:class:`Garden` builds the scenegraph: a lawn with a promenade across it and a pond beside it, palms and broad-leaved trees, flowering
borders with shrubs behind them, long grass, benches and people, and a skyline in haze beyond the trees.  The leaves are alpha-cut cards
whose pictures have veins and a variation of colour (:mod:`~OpenGLContext.bin.showcase.gardenmap`) and whose materials let light through
(``diffuseTransmission``), so a leaf with the sun behind it glows.  What the scene shows of the engine:

* the traced shadow of the sun through the canopy falls on the path and the people as a mottle of light, since the rays test each leaf
  card's alpha (``docs/vulkan.rst#vulkan-foliage-rays``);
* the green of the leaves lights the underside of the canopy and the ground in its shade, as ``rayTracedGI`` gathers it;
* trees sway in the weather's wind (:class:`~OpenGLContext.scenegraph.vegetation.wind.WindSway`) and the rays meet the leaning trees;
* the pond reflects the trees (``rayTracedWater``).

:meth:`Garden.press` applies a key to those nodes and to the context's definition.
"""
from __future__ import annotations

import math
from collections.abc import Iterable
from typing import Any, ClassVar

import numpy as np

from OpenGLContext.bin.showcase import bridgemap, bridgeplan, build, daytown, flatten, gardenmap
from OpenGLContext.bin.showcase.cast import Cast, routes_of
from OpenGLContext.bin.showcase.materials import Materials, paint
from OpenGLContext.scenegraph import basenodes, dusksky, surfaces
from OpenGLContext.scenegraph.fog import Fog
from OpenGLContext.scenegraph.vegetation.wind import WindSway
from OpenGLContext.scenegraph.weather import Weather

__all__ = ['EXTENT', 'Garden', 'POND', 'SUN_AZIMUTH', 'TIMES', 'WALKS', 'ground_height']

#: The sun's height in degrees for each time of day the ``n`` key steps through.
TIMES: tuple[tuple[str, float], ...] = (('afternoon', 38.0), ('late afternoon', 26.0), ('noon', 58.0))
#: The sun's azimuth in degrees from -z toward +x: it stands over the park's south, a little to the west.
SUN_AZIMUTH = 200.0
#: The panorama's width in pixels.
SKY_WIDTH = 2048
#: The lawn runs from -EXTENT to EXTENT along x, and from -DEPTH to FRONT along z; beyond it the ground is flat.
EXTENT, DEPTH, FRONT = 150.0, 70.0, 90.0
#: The ground beyond the lawn runs to this distance in every direction.
REACH = 900.0
#: The pond's rectangle: x0, x1, z0, z1, and the heights of its bed and of the water above it.
POND = (-17.0, 27.0, 17.0, 37.0)
POND_BED, WATER_LEVEL = -1.0, -0.22
#: The promenade's half width across z, and the half width of the path to the pond.
PROMENADE, SPUR = 1.7, 1.0
#: Where people walk, as lines on the ground ``(x, z)``: along the promenade, and down the path to the pond, stopping 3 m short of the bench at its end.
WALKS = {'promenade': ((-62.0, 0.0), (62.0, 0.0)), 'pond path': ((0.0, 3.5), (0.0, 13.6))}
#: The sun's radiance as a directional light, linear, and its colour.
SUN_INTENSITY = 7.5
SUN_COLOUR = (1.0, 0.9, 0.74)
FIELD_OF_VIEW = 1.0
#: The wind's velocity in metres a second on the promenade's side and across it.
WIND = (1.0, 0.0, 0.25)
_UP = (0.0, 1.0, 0.0)


def _yaw(angle: float) -> tuple[float, float, float, float]:
    return (0.0, 1.0, 0.0, angle)


def _smooth(low: float, high: float, value: np.ndarray) -> np.ndarray:
    t = np.clip((value - low) / (high - low), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def ground_height(x: np.ndarray, z: np.ndarray) -> np.ndarray:
    """The lawn's height at ``(x, z)``: low swells that fall away to the promenade, which is level, and the bowl of the pond's bed."""
    x, z = np.asarray(x, np.float64), np.asarray(z, np.float64)
    swells = 0.55 * np.sin(x * 0.045 + 1.3) * np.cos(z * 0.06 - 0.4) + 0.35 * np.sin(x * 0.11 + z * 0.09) + 0.12 * np.sin(x * 0.31 - z * 0.27)
    level = _smooth(3.0, 11.0, np.abs(z))
    pond = (x >= POND[0] + 0.3) & (x <= POND[1] - 0.3) & (z >= POND[2] + 0.3) & (z <= POND[3] - 0.3)
    return np.where(pond, POND_BED, swells * level)


class Garden:
    """The scene's nodes and what each key does to them; builds the whole scene on construction.

    ``detail`` scales the resolution of the generated maps (1.0 is the shipped one), ``seed`` varies what is scattered, ``omit`` leaves out parts for measuring
    them (``'people'``, ``'skyline'``, ``'trees'``, ``'beds'``, ``'grass'``, ``'sway'``), ``time`` is the index into :data:`TIMES` to start at, ``windspeed`` is
    the wind in metres a second and ``clock`` holds the wind's clock still at that many seconds (below zero it follows the engine's).
    """

    KEYS: ClassVar[dict[str, str]] = {
        'i': 'traced global illumination on and off',
        'p': 'the reference path trace of the bounce light on and off',
        'n': 'time of day: afternoon, late afternoon, noon',
        's': 'traced shadows on and off',
        'g': 'traced reflections on and off',
        'o': 'traced occlusion on and off',
        'f': 'volumetric fog on and off',
        'v': 'the wind: still, breeze, gale',
        '[': 'a thinner haze',
        ']': 'a thicker haze',
        't': 'temporal anti-aliasing: taa, taau, off',
        'e': 'exposure down and up',
    }
    #: The wind's speeds the ``v`` key steps through, in metres a second.
    WINDS: ClassVar[tuple[tuple[str, float], ...]] = (('still', 0.0), ('breeze', 5.0), ('gale', 11.0))

    def __init__(self, detail: float = 1.0, seed: int = 1, *, omit: Iterable[str] = (), time: int = 0, windspeed: float = 5.0, clock: float = -1.0,
                 towers: int = 7, people: bool = True) -> None:
        from OpenGLContext.scenegraph.hdrbackground import HDRBackground

        self.detail = detail
        self.seed = seed
        self.omit = frozenset(omit) | (frozenset() if people else frozenset(['people']))
        self.rng = np.random.default_rng(seed)
        self.m = Materials()
        self.time = time % len(TIMES)
        self.weather = Weather(wetness=0.0, puddles=0.0, rainIntensity=0.0, windDirection=WIND, windSpeed=windspeed, clock=clock)
        self.fog = Fog(color=(0.74, 0.82, 0.92), extinction=0.0011, anisotropy=0.6, ambientIntensity=0.12, heightFalloff=0.014,
                       aerialPerspective=1.0, aerialDistanceScale=1.0, hazeSource='sky')
        self.sway = WindSway(self.weather, rate=24.0, reach=70.0)
        self.routes: list[tuple[Any, str, Any, str]] = []
        self.placed: list[Any] = []
        self.swaying: list[Any] = []
        self._dull: dict[Any, Any] = {}
        self._skies: dict[int, Any] = {}
        self.sky = HDRBackground(image=self._panorama(self.time), exposure=1.0)
        self.sun = basenodes.DirectionalLight(direction=tuple(float(v) for v in -self.sun_toward()), color=SUN_COLOUR, intensity=SUN_INTENSITY, shadows=True)
        self.children: list[Any] = [
            basenodes.NavigationInfo(headlight=False, type=['WALK', 'ANY'], speed=2.5, avatarSize=[0.4, 1.7, 0.5]),
            self.viewpoint('garden_walk', 0.0), self.sky, self.sun, self.weather, self.fog]
        self._materials()
        self._terrain()
        self._pond()
        self._skyline(towers)
        self._populate()
        #: The people, animated: standing, talking, sitting and walking the routes of :data:`WALKS`.
        self.cast = Cast(routes_of(WALKS), ground=ground_height)
        self.cast.adopt(self.placed)
        self.children += flatten.flatten([asset for asset in self.placed if asset not in self.cast.moving], masked=True)
        self._eye: Any = lambda: (0.0, 1.7, 0.0)

    # -- the sun and the sky ----------------------------------------------------------
    @property
    def elevation(self) -> float:
        """The sun's height above the horizon, in degrees."""
        return TIMES[self.time][1]

    def sun_toward(self) -> np.ndarray:
        """The unit vector from the ground toward the sun."""
        return bridgeplan.sun_toward(SUN_AZIMUTH, self.elevation)

    def _panorama(self, step: int) -> Any:
        if step not in self._skies:
            self._skies[step] = dusksky.dusk_panorama(SKY_WIDTH if self.detail >= 1.0 else SKY_WIDTH // 2, sun_azimuth=math.radians(SUN_AZIMUTH),
                                                      sun_elevation=TIMES[step][1], cloud=0.35, haze=0.2, brightness=1.0, stars=False)
        return self._skies[step]

    @staticmethod
    def viewpoint(name: str, seconds: float = 0.0) -> Any:
        """A ``Viewpoint`` at the eye of the camera path ``name`` at ``seconds``, facing what the path looks at."""
        from OpenGLContext.bin.showcase.main import path_file  # noqa: PLC0415 the path files are the command's
        from OpenGLContext.viewer.camerapath import CameraPath  # noqa: PLC0415 only the viewpoint needs it

        eye, yaw, pitch = CameraPath.read(path_file(name)).pose_at(seconds)
        return Garden._facing(eye, yaw, pitch, name)

    @staticmethod
    def look_from(eye: tuple[float, float, float], target: tuple[float, float, float], description: str = '') -> Any:
        """A ``Viewpoint`` at ``eye`` facing ``target``."""
        from OpenGLContext.viewer.camerapath import CameraPath  # noqa: PLC0415 only the viewpoint needs it

        position, yaw, pitch = CameraPath([eye, eye], 1.0, look=[target, target]).pose_at(0.0)
        return Garden._facing(position, yaw, pitch, description)

    @staticmethod
    def _facing(eye: Any, yaw: float, pitch: float, description: str) -> Any:
        from OpenGLContext import quaternion  # noqa: PLC0415 only the viewpoint needs it

        turn = quaternion.fromXYZR(0, 1, 0, yaw) * quaternion.fromXYZR(1, 0, 0, pitch)
        x, y, z, angle = turn.XYZR()
        return basenodes.Viewpoint(position=tuple(float(v) for v in eye), orientation=(float(x), float(y), float(z), float(angle)), fieldOfView=FIELD_OF_VIEW, description=description)

    # -- materials ---------------------------------------------------------------------
    def _px(self, base: float) -> float:
        return max(8.0, base * self.detail)

    def _materials(self) -> None:
        add, px = self.m.add, self._px
        pbr = lambda maps, **f: surfaces.pbr_material(maps, relief=2.0, roughness=1.0, metallic=0.0, **f)  # noqa: E731 one call shape for them all
        add('lawn', pbr(bridgemap.grass_lawn((8.0, 8.0), px(48.0), 51)))
        add('paving', pbr(bridgemap.paving((4.0, 4.0), px(56.0), 41, colour=(0.5, 0.45, 0.38))))
        add('paving_b', pbr(bridgemap.paving((4.0, 4.0), px(56.0), 42, colour=(0.47, 0.43, 0.37))))
        add('ashlar', pbr(bridgemap.ashlar((5.4, 5.4), px(48.0), 61, colour=(0.52, 0.5, 0.44))))
        add('ashlar_wet', pbr(bridgemap.ashlar((5.4, 5.4), px(40.0), 62, colour=(0.3, 0.36, 0.26))))
        add('bed', pbr(bridgemap.canal_bed((8.0, 8.0), px(20.0), 71)))
        add('roof_tar', paint((0.09, 0.09, 0.095), 0.9))
        m = self.m
        m['galvanised']  # noqa: B018 made now so the first use is not a pause

    # -- the ground --------------------------------------------------------------------
    def _terrain(self) -> None:
        nodes: list[Any] = []
        # the lawn as one surface over the rectangle the park occupies, the rest of the ground flat and as far as the sky
        step = 1.5 if self.detail >= 1.0 else 3.0
        nodes.append(build.static_shape(build.grid_surface(-EXTENT, EXTENT, -DEPTH, FRONT, lambda x, z: float(ground_height(np.asarray(x), np.asarray(z))), step=step, repeat=(8.0, 8.0)), self.m['lawn']))
        for x0, x1, z0, z1 in ((-REACH, REACH, -REACH, -DEPTH), (-REACH, REACH, FRONT, REACH), (-REACH, -EXTENT, -DEPTH, FRONT), (EXTENT, REACH, -DEPTH, FRONT)):
            nodes.append(build.static_shape(build.grid_surface(x0, x1, z0, z1, lambda x, z: 0.0, step=max(x1 - x0, z1 - z0) / 2.0, repeat=(8.0, 8.0)), self.m['lawn']))
        # the promenade across the park and the path to the pond, laid a little over the lawn
        for material, (x0, x1, z0, z1) in ((self.m['paving'], (-EXTENT, EXTENT, -PROMENADE, PROMENADE)), (self.m['paving_b'], (-SPUR, SPUR, PROMENADE - 0.05, POND[2] - 0.2))):
            nodes.append(build.static_shape(build.grid_surface(x0, x1, z0, z1, lambda x, z: 0.02, step=max(x1 - x0, z1 - z0) / max(1, int((x1 - x0 + z1 - z0) / 6.0)),
                                                                repeat=(4.0, 4.0)), material))
        edge = build.Kit()
        for z in (-PROMENADE - 0.08, PROMENADE + 0.08):
            edge.add(self.m['kerb'], surfaces.moved(surfaces.block((2.0 * EXTENT, 0.12, 0.16), repeat=2.0), (0.0, 0.05, z)))
        nodes += edge.shapes()
        self.children += nodes

    def _pond(self) -> None:
        from OpenGLContext.scenegraph.water import BREEZE, water_surface

        x0, x1, z0, z1 = POND
        sheet = water_surface(x0, x1, z0, z1, level=WATER_LEVEL, resolution=129, style=BREEZE, on_gpu=True)
        self.water = basenodes.Shape(geometry=sheet, appearance=sheet.appearance)
        self.sheet = sheet
        self.children.append(self.water)
        wall = build.Kit()
        rise, depth = 0.15 - POND_BED, 0.5
        for cx, cz, sx, sz in (((x0 + x1) / 2, z0 - depth / 2, x1 - x0 + 2 * depth, depth), ((x0 + x1) / 2, z1 + depth / 2, x1 - x0 + 2 * depth, depth),
                               (x0 - depth / 2, (z0 + z1) / 2, depth, z1 - z0), (x1 + depth / 2, (z0 + z1) / 2, depth, z1 - z0)):
            wall.add(self.m['ashlar'], surfaces.moved(surfaces.block((sx, rise, sz), repeat=5.4), (cx, POND_BED + rise / 2 - 0.1, cz)))
        self.children += wall.shapes()
        bed = build.static_shape(build.grid_surface(x0, x1, z0, z1, lambda x, z: POND_BED - 0.05, step=(x1 - x0) / 2.0, repeat=(8.0, 8.0)), self.m['bed'])
        self.children.append(bed)

    # -- buildings ---------------------------------------------------------------------
    def _skyline(self, towers: int) -> None:
        if 'skyline' in self.omit or towers <= 0:
            return
        blocks = [t for t in daytown.plan_towers(15, towers, 320.0, 900.0, forward=math.pi, spread=math.radians(110)) if abs(t.z) > 120.0]
        self.town = daytown.DayTown(self.m, blocks, self.detail)
        self.children += self.town.nodes

    # -- what stands about -----------------------------------------------------------------
    def _daylight(self, node: Any) -> None:
        """Take the light nodes out of the asset under ``node`` and the glow out of its parts: nothing is lit in full sun."""
        node.children = [c for c in node.children if not isinstance(c, (basenodes.PointLight, basenodes.SpotLight, basenodes.DirectionalLight))]
        if getattr(node, 'lights', None) is not None:
            node.lights = []
        for child in node.children:
            if isinstance(child, basenodes.Shape):
                look = child.appearance
                material = getattr(look, 'material', None)
                if material is not None and hasattr(material, 'emissiveStrength') and float(max(material.emissiveColor)) * float(material.emissiveStrength) > 0.0:
                    if look not in self._dull:
                        dull = look.copy()
                        dull.material = material.copy()
                        dull.material.emissiveStrength = 0.0
                        self._dull[look] = dull
                    child.appearance = self._dull[look]
                    if getattr(child.geometry, 'appearance', None) is look:
                        child.geometry.appearance = child.appearance
            elif isinstance(child, basenodes.Transform):
                self._daylight(child)

    def _place(self, asset: Any, x: float, z: float, yaw: float = 0.0, y: float | None = None, *, sways: float = 0.0) -> Any:
        self._daylight(asset)
        asset.translation = (x, float(ground_height(np.asarray(x), np.asarray(z))) if y is None else y, z)
        asset.rotation = _yaw(yaw)
        self._pool(asset)
        if sways > 0.0 and 'sway' not in self.omit:
            self._sway(asset, x, z, yaw, sways)
        else:
            self.children.append(asset)
            self.placed.append(asset)
        return asset

    def _sway(self, asset: Any, x: float, z: float, yaw: float, stiffness: float) -> None:
        """Stand ``asset`` in a group that leans about its base in the wind, its crown groups turning further about their pivots."""
        base = asset.translation
        asset.translation = (0.0, 0.0, 0.0)
        lean = basenodes.Transform(translation=base, children=[asset])
        self.sway.add(lean, (x, z), stiffness)
        for name, share in (('crown', 0.7), ('crown.outer', 0.55), ('crown.mid', 0.8), ('crown.inner', 1.15)):
            part = asset.named.get(name)
            if part is not None:
                self.sway.add(part, (x + 0.37 * len(name), z), stiffness * share, yaw=yaw)
        self.swaying.append(lean)
        self.children.append(lean)

    @staticmethod
    def _pool(node: Any) -> None:
        """Mark the static meshes under ``node`` as unique, which the Vulkan pass keeps in its pooled store."""
        for child in getattr(node, 'children', ()) or ():
            mesh = getattr(child, 'geometry', None)
            if mesh is not None and hasattr(mesh, 'static') and mesh.static:
                mesh.unique = True
            Garden._pool(child)

    def _populate(self) -> None:
        from OpenGLContext.bin.showcase.assets import lamps, people, props, vegetation

        rng = self.rng
        # palms along the promenade, on the south side so that their fronds stand over it, and fewer on the north
        if 'trees' not in self.omit:
            for k, x in enumerate(np.arange(-54.0, 58.0, 11.0)):
                self._place(vegetation.palm(k + 1, 8.5 + 3.0 * float(rng.random())), float(x) + 3.0 * float(rng.random()), 6.0 + 2.0 * float(rng.random()), float(rng.random()) * 6.0,
                            sways=1.6)
            for k, x in enumerate(np.arange(-46.0, 50.0, 17.0)):
                self._place(vegetation.palm(30 + k, 9.5 + 2.0 * float(rng.random())), float(x), -7.0 - 2.0 * float(rng.random()), float(rng.random()) * 6.0, sways=1.6)
            # two trees that stand over the promenade's south side, which the camera paths pass beneath, and broad-leaved trees behind the palms and around the pond
            self._place(vegetation.tree(900, 10.5, vegetation.CANOPY), 5.0, 4.8, 0.0, sways=2.4)
            self._place(vegetation.tree(901, 9.5, vegetation.CANOPY), 9.5, -6.0, 2.0, sways=2.4)
            for k, (x, z) in enumerate([(float(x), 11.0 + 6.0 * float(rng.random())) for x in np.arange(-60.0, 62.0, 13.0)]
                                       + [(float(x), -12.0 - 6.0 * float(rng.random())) for x in np.arange(-52.0, 55.0, 15.0)]
                                       + [(-21.0, 27.0), (31.0, 24.0), (30.0, 34.0), (-8.0, 40.0), (10.0, 41.0), (20.0, 43.0), (-24.0, 36.0)]):
                self._place(vegetation.tree(k + 1, 7.0 + 3.5 * float(rng.random()), vegetation.CANOPY), x, z, float(rng.random()) * 6.0, sways=2.4)
            for k in range(46):
                x = float(rng.uniform(-70.0, 70.0))
                z = float(rng.choice((-1.0, 1.0))) * float(rng.uniform(4.6, 8.0))
                size, turn = 0.7 + 0.6 * float(rng.random()), float(rng.random()) * 6.0
                if z > 0.0 and abs(x) < 3.0:
                    continue
                self._place(vegetation.shrub(k, size, vegetation.CANOPY, dense=True), x, z, turn)
            for x in (-70.0, 70.0):
                self._place(vegetation.hedge(40.0), x, 18.0)
        # flowering borders on both sides of the promenade, and long grass beyond them
        if 'beds' not in self.omit:
            palette = (('pink', 'white', 'yellow'), ('red', 'yellow', 'white'), ('violet', 'pink', 'white'), ('yellow', 'red', 'pink'))
            for k, x in enumerate(np.arange(-44.0, 46.0, 6.0)):
                for side in (-1.0, 1.0):
                    if rng.random() < 0.15 or (side > 0.0 and abs(x) < 3.0):
                        continue
                    self._place(vegetation.flower_bed(4.4, 1.2, k * 2 + int(side > 0), palette[(k + int(side > 0)) % len(palette)]), float(x), side * (PROMENADE + 1.05), 0.0)
        if 'grass' not in self.omit:
            for k in range(70):
                x = float(rng.uniform(-60.0, 60.0))
                z = float(rng.choice((-1.0, 1.0))) * float(rng.uniform(3.8, 16.0))
                if POND[0] - 2.0 < x < POND[1] + 2.0 and abs(z) > 9.0 and z > 0:
                    continue
                self._place(vegetation.grass_patch(1.0 + 0.8 * float(rng.random()), k), x, z, float(rng.random()) * 6.0)
            for k in range(10):
                x = float(rng.uniform(POND[0], POND[1]))
                self._place(vegetation.grass_patch(1.4, 100 + k), x, POND[2] - 1.0 - float(rng.random()), 0.0)
        # benches, lamps, bins: the promenade's furniture
        for x in (-22.0, 14.0, 38.0):
            self._place(props.bench(), x, -PROMENADE - 0.45 - 1.6, math.pi)
        self._place(props.bench(), 0.0, POND[2] - 1.2, math.pi / 2)
        for x in (-34.0, -8.0, 22.0, 48.0):
            self._place(lamps.street_lamp('post', 4.2, lit=False), x, PROMENADE + 0.4, 0.0)
        self._place(props.trash_can(), -14.0, PROMENADE + 0.5, 0.0)
        self._place(props.trash_can(), 31.0, -PROMENADE - 0.5, 0.0)
        # people on the promenade and the lawn
        if 'people' not in self.omit:
            spots = ((1, 'walk', -20.0, 1.15, 1.57), (2, 'walk', -12.0, -1.1, -1.57), (3, 'stand', -6.0, 4.4, 0.4), (4, 'walk', 11.0, 1.2, 1.57), (5, 'phone', 16.0, -1.55, 0.3),
                     (6, 'walk', 21.0, -1.15, -1.57), (7, 'wait', 27.0, 1.55, 3.0), (8, 'walk', 0.0, 7.0, 0.0), (9, 'stand', 20.0, 6.5, 3.5), (10, 'walk', 0.0, 11.0, 3.14))
            for seed, pose, x, z, yaw in spots:
                self._place(people.pedestrian(seed, pose), x, z, yaw, y=0.02)
            self._place(people.pedestrian(11, 'sit'), 14.0, -PROMENADE - 2.0, math.pi)
            self._place(people.dog(1), -5.0, 3.0, 0.8)

    # -- the keys ----------------------------------------------------------------------
    def start(self, context: Any) -> None:
        """Step the swaying groups each frame on ``context``, within reach of its camera."""
        from OpenGLContext.events import systemtime  # noqa: PLC0415 only a window's clock needs it

        self._eye = lambda: context.getViewPlatform().position
        context.animate(lambda _step: self.sway.update(systemtime.systemTime(), self._eye()))
        self.cast.start(context)

    def settle(self, engine_time: float = 0.0, eye: Any = None) -> int:
        """Set the swaying groups for ``engine_time`` seconds at once, for a still or a test; the number of groups set."""
        self.cast.settle(engine_time, eye=eye)
        return self.sway.update(engine_time, eye if eye is not None else self._eye(), every=True)

    def press(self, key: str, definition: Any) -> str:
        """Apply ``key`` to the scene and ``definition``; a line saying what it now is, or an empty one for a key the scene does not use."""
        if key == 'i':
            on = not bool(definition.rayTracedGI)
            definition.rayTracedGI = definition.screenSpaceGI = on
            return 'traced global illumination %s' % ('on' if on else 'off')
        if key == 'p':
            on = int(definition.rayTracedGIReference) == 0
            definition.rayTracedGIReference = 6 if on else 0
            if on:
                definition.rayTracedGIRays, definition.rayTracedGIRange = 16, 1000.0
            return 'reference path trace %s' % ('on' if on else 'off')
        if key == 'n':
            self.time = (self.time + 1) % len(TIMES)
            self.sky.setImage(self._panorama(self.time))
            self.sun.direction = tuple(float(v) for v in -self.sun_toward())
            return 'time: %s, the sun %d degrees up' % (TIMES[self.time][0], TIMES[self.time][1])
        if key == 'v':
            speeds = [speed for _name, speed in self.WINDS]
            now = min(range(len(speeds)), key=lambda i: abs(speeds[i] - self.weather.windSpeed))
            name, speed = self.WINDS[(now + 1) % len(self.WINDS)]
            self.weather.windSpeed = speed
            return 'wind: %s, %g metres a second' % (name, speed)
        if key == 's':
            definition.rayTracedShadows = not bool(definition.rayTracedShadows)
            return 'traced shadows %s' % ('on' if definition.rayTracedShadows else 'off')
        if key == 'g':
            definition.rayTracedReflections = not bool(definition.rayTracedReflections)
            return 'traced reflections %s' % ('on' if definition.rayTracedReflections else 'off')
        if key == 'o':
            definition.rayTracedOcclusion = not bool(definition.rayTracedOcclusion)
            return 'traced occlusion %s' % ('on' if definition.rayTracedOcclusion else 'off')
        if key == 'f':
            definition.volumetricFog = not bool(definition.volumetricFog)
            return 'volumetric fog %s' % ('on' if definition.volumetricFog else 'off')
        if key in '[]':
            density = float(definition.volumetricFogDensity) * (0.6 if key == '[' else 1.6)
            definition.volumetricFogDensity = min(8.0, max(0.1, density))
            return 'haze density %.2g times' % definition.volumetricFogDensity
        if key == 't':
            modes = ('taa', 'taau', 'off')
            mode = str(definition.temporalAA)
            definition.temporalAA = modes[(modes.index(mode) + 1) % 3] if mode in modes else modes[0]
            return 'temporal anti-aliasing: %s' % definition.temporalAA
        if key == 'e':
            definition.exposure = float(definition.exposure) * 1.25 if float(definition.exposure) < 0.8 else 0.4
            return 'exposure %.2g' % definition.exposure
        return ''

    @classmethod
    def help(cls) -> str:
        """The keys, one to a line."""
        return '\n'.join('  %s -- %s' % item for item in cls.KEYS.items())
