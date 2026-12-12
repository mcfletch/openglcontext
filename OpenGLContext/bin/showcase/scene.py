"""The showcase scene: a petrol station at dusk beside a road, with a skyline behind it.  No GL.

:class:`Showcase` builds the scenegraph, from the ground, the station, the signs and the skyline of this package and the content
of :mod:`~OpenGLContext.bin.showcase.assets`, and holds the nodes the keys change: the weather, the fog, the sky and the lamps.
:meth:`Showcase.press` applies a key to those nodes and to the context's definition.  Two cars drive the road on
``TimeSensor`` and ``PositionInterpolator`` routes, which :attr:`Showcase.routes` lists for the window to add to its scenegraph.
"""
from __future__ import annotations

import math
from collections.abc import Iterable
from typing import Any, ClassVar

import numpy as np

from OpenGLContext.bin.showcase import build, flatten, ground, layout, signs, skyline, station
from OpenGLContext.bin.showcase.cast import Cast, routes_of
from OpenGLContext.bin.showcase.materials import LIGHT_THRESHOLD, Materials
from OpenGLContext.scenegraph import basenodes, dusksky, surfaces
from OpenGLContext.scenegraph.fog import Fog
from OpenGLContext.scenegraph.weather import Weather
from OpenGLContext.scenegraph.weathersky import WeatherSky

__all__ = ['DUSK_SKY', 'Showcase', 'TIMES']

#: The sky's night parameter for each time of day the ``n`` key steps through.
TIMES: tuple[tuple[str, float], ...] = (('dusk', 0.0), ('late dusk', 0.45), ('night', 1.0))
#: The panorama's width in pixels.
DUSK_SKY = 2048

#: The multiplier on the drawn sky, which is brighter than the light it gives the scene.
SKY_EXPOSURE = 1.0
_UP = (0.0, 1.0, 0.0)


def _yaw(angle: float) -> tuple[float, float, float, float]:
    return (0.0, 1.0, 0.0, angle)


class Showcase:
    """The scene's nodes and what each key does to them; builds the whole scene on construction.

    ``detail`` scales the resolution of the generated maps (1.0 is the shipped one) and ``seed`` varies the placement of what is
    scattered.  :attr:`children` is the scene's list, :attr:`routes` the routes of its animation.
    """

    KEYS: ClassVar[dict[str, str]] = {
        'r': 'rain on and off',
        'w': 'wetness: dry, damp, wet',
        'f': 'volumetric fog on and off',
        '[': 'a thinner haze',
        ']': 'a thicker haze',
        'n': 'time of day: dusk, late dusk, night',
        'c': 'cloud: clear, broken, overcast',
        'e': 'emissive shapes as lights on and off',
        's': 'traced shadows on and off',
        'g': 'traced reflections on and off',
        'o': 'traced occlusion on and off',
        'i': 'traced global illumination on and off',
        'l': 'the street lamps on and off',
        't': 'temporal anti-aliasing: taa, taau, off',
        'p': 'change the prices on the totem',
    }

    def __init__(self, detail: float = 1.0, seed: int = 1, *, towers: int = 14, traffic: bool = True, omit: Iterable[str] = (), models: Any = None) -> None:
        from OpenGLContext.scenegraph.hdrbackground import HDRBackground

        self.detail = detail
        self.seed = seed
        self.traffic = traffic
        #: The :class:`~OpenGLContext.bin.showcase.assets.gltfcars.CarModels` the cars are drawn from where they have a model, or None for the procedural cars.
        self.models = models
        self.models_made: list[Any] = models.made if models is not None else []
        #: Parts of the scene to leave out, for measuring what each costs: 'litter', 'midrise', 'people', 'planters', 'sway'.
        self.omit = frozenset(omit)
        self.m = Materials()
        self.rng = np.random.default_rng(seed)
        self.weather = Weather(wetness=0.5, puddles=0.18, rainIntensity=0.08, overcast=1.0, windDirection=(1.0, 0.0, 0.3), windSpeed=2.0, clock=-1.0)
        self.fog = Fog(color=(0.95, 0.55, 0.32), extinction=0.011, anisotropy=0.6, ambientIntensity=0.09, heightFalloff=0.04,
                        aerialPerspective=1.0, aerialDistanceScale=1.0, hazeSource='color')
        self.routes: list[tuple[Any, str, Any, str]] = []
        self.placed: list[Any] = []
        self.lamps: list[Any] = []
        self.lamp_intensity: list[float] = []
        self.time = 0
        self._skies: dict[tuple[int, float], Any] = {}
        self.sky = HDRBackground(exposure=SKY_EXPOSURE)
        #: Repaints the panorama where the weather's overcast changes (key ``c``) or the time of day does (key ``n``).
        self.weather_sky = WeatherSky(self.sky, self.weather, self._panorama, levels=2)
        self.moon = basenodes.DirectionalLight(direction=(0.35, -0.5, -0.8), color=(0.18, 0.30, 1.0), intensity=0.9, shadows=False)
        self.children: list[Any] = [
            basenodes.NavigationInfo(headlight=False, type=['WALK', 'ANY'], speed=3.0, avatarSize=[0.4, 1.7, 0.5]),
            self.viewpoint('hero', 0.0),
            self.sky, self.moon, self.weather, self.fog]
        self.ground = ground.Ground(self.m, detail)
        self.station = station.Station(self.m, detail)
        self.signs = signs.Signs(self.m, detail=detail)
        self.skyline = skyline.Skyline(self.m, detail, seed=2, count=towers, midrise='midrise' not in self.omit)
        for part in (self.ground, self.station, self.signs, self.skyline):
            self.children += part.nodes
        self.children += self.station.lights + self.signs.lights
        self._populate()
        #: The people, animated: standing, talking, sitting and walking the routes of :data:`~OpenGLContext.bin.showcase.layout.WALKS`.
        self.cast = Cast(routes_of(layout.WALKS),
                         ground=lambda x, z: np.array([layout.ground_height(float(a), float(b)) for a, b in zip(x, z, strict=True)]))
        self.cast.adopt(self.placed)
        self.children += flatten.flatten([asset for asset in self.placed if asset not in self.cast.moving and asset not in self.models_made])

    @staticmethod
    def viewpoint(name: str, seconds: float = 0.0) -> Any:
        """A ``Viewpoint`` at the eye of the camera path ``name`` at ``seconds``, facing what the path looks at."""
        from OpenGLContext import quaternion  # noqa: PLC0415 only the viewpoint needs it
        from OpenGLContext.bin.showcase.main import path_file  # noqa: PLC0415 the path files are the command's
        from OpenGLContext.viewer.camerapath import CameraPath  # noqa: PLC0415 only the viewpoint needs it

        eye, yaw, pitch = CameraPath.read(path_file(name)).pose_at(seconds)
        turn = quaternion.fromXYZR(0, 1, 0, yaw) * quaternion.fromXYZR(1, 0, 0, pitch)
        x, y, z, angle = turn.XYZR()
        return basenodes.Viewpoint(position=tuple(float(v) for v in eye), orientation=(float(x), float(y), float(z), float(angle)), description=name)

    # -- the people ---------------------------------------------------------------
    def start(self, context: Any) -> None:
        """Step the people each frame on ``context``, posed on its device and by what its camera sees."""
        self.cast.start(context)

    def settle(self, seconds: float = 0.0, eye: Any = None) -> int:
        """Run the people ``seconds`` on and pose each where it has got to, for a still or a test; the number posed."""
        return self.cast.settle(seconds, eye=eye)

    # -- the sky -----------------------------------------------------------------
    def _panorama(self, overcast: float) -> Any:
        """The panorama of the time of day and ``overcast``, painted once."""
        key = (self.time, overcast)
        if key not in self._skies:
            self._skies[key] = dusksky.dusk_panorama(DUSK_SKY if self.detail >= 1.0 else DUSK_SKY // 2, night=TIMES[self.time][1], sun_azimuth=math.radians(40.0),
                                                     sun_elevation=1.5, brightness=1.2, haze=0.7, overcast=overcast)
        return self._skies[key]

    # -- placement ---------------------------------------------------------------
    def _place(self, asset: Any, x: float, z: float, yaw: float = 0.0, y: float | None = None) -> Any:
        asset.translation = (x, layout.ground_height(x, z) if y is None else y, z)
        asset.rotation = _yaw(yaw)
        for name, light in asset.named.items():
            if name.startswith('headlamp') and hasattr(light, 'color'):
                light.color = (0.86, 0.93, 1.0)
        self._pool(asset)
        self.children.append(asset)
        self.placed.append(asset)
        return asset

    def _populate(self) -> None:
        from OpenGLContext.bin.showcase.assets import gltfcars, people, props, vegetation

        # pumps on the islands, one each side of each end, facing the cars
        for k, (x, z, _) in enumerate(self.station.pump_places):
            self._place(props.gas_pump(k), x, z, 0.0 if k % 2 == 0 else math.pi)

        # street lamps along both kerbs, sodium with a few cool LEDs; their arms reach over the road
        for number, x in enumerate(np.arange(-84.0, 90.0, 24.0)):
            for side, z, yaw in ((0, layout.KERB_NEAR - 0.9, math.pi), (1, layout.KERB_FAR + 0.9, 0.0)):
                shifted = float(x) + (12.0 if side else 0.0)
                lamp = self._place(props.street_lamp('cobra', 8.6), shifted, z, yaw)
                if number % 2 == 1:
                    for light in lamp.lights:
                        light.color = (0.72, 0.86, 1.0)
                self.lamps.append(lamp)
                self.lamp_intensity += [float(light.intensity) for light in lamp.lights]

        # parked and standing cars
        self._place(gltfcars.car_of(self.models, 'lowrider', paint='#1d6b3c', seed=1, underglow='#20ff60'), -10.5, -1.4, math.pi / 2)
        self._place(gltfcars.car_of(self.models, 'suv', paint='#5a5d66', seed=2), 6.5, -7.0, -math.pi / 2)
        self._place(gltfcars.car_of(self.models, 'pickup', paint='#8a3b20', seed=3), 17.0, -8.6, 0.35)
        self._place(gltfcars.car_of(self.models, 'police', paint='#e8e8ec', seed=4), -32.0, layout.KERB_FAR - 0.9, -math.pi / 2, y=layout.ROAD_FLOOR)
        self._place(gltfcars.car_of(self.models, 'sedan', paint='#2a3f7a', seed=5), 24.0, layout.KERB_FAR - 0.9, math.pi / 2, y=layout.ROAD_FLOOR)
        self._place(gltfcars.car_of(self.models, 'suv', paint='#d8d8d0', seed=6, lights_on=False), -54.0, layout.KERB_FAR - 0.9, -math.pi / 2, y=layout.ROAD_FLOOR)
        if self.traffic:
            self._drive(gltfcars.car_of(self.models, 'suv', paint='#b81e2d', seed=7), 13.6, 90.0, -90.0, 46.0)
            self._drive(gltfcars.car_of(self.models, 'sedan', paint='#d9b020', seed=8), 18.3, -90.0, 90.0, 52.0)

        # people and a dog
        for seed, pose, x, z, yaw in ((1, 'stand', -5.6, -2.6, math.pi), (2, 'wait', -27.0, 3.6, 2.67), (3, 'sit', -25.0, layout.KERB_NEAR - 0.3, math.pi),
                                      (4, 'phone', 4.0, 7.0, 2.6), (5, 'stand', -13.5, layout.KERB_NEAR - 0.6, math.pi), (6, 'walk', 45.0, 10.0, -1.2),
                                      (7, 'stand', 22.0, -11.5, 0.0), (8, 'walk', -16.0, 22.7, 1.6)):
            self._place(people.pedestrian(seed, pose), x, z, yaw)
        for seed, pose, x, z, yaw in () if 'people' in self.omit else ((9, 'walk', -48.0, 5.5, -1.2), (10, 'phone', -14.0, 9.4, 2.4), (11, 'stand', -3.5, 5.2, 0.3),
                                      (4, 'walk', -30.0, -9.8, 0.0)):
            self._place(people.pedestrian(seed, pose), x, z, yaw)
        for seed, pose, x, z, yaw in () if 'people' in self.omit else ((5, 'wait', -14.6, -10.9, 0.15), (3, 'phone', -13.3, -11.2, -0.1), (6, 'stand', -12.1, -10.8, 0.2), (7, 'stand', -10.5, 0.7, math.pi),
                                      (8, 'wait', 30.4, layout.KERB_FAR + 1.5, 0.2), (1, 'wait', 31.6, layout.KERB_FAR + 1.7, -0.2), (11, 'sit', 27.2, layout.KERB_FAR + 2.35, 0.0)):
            self._place(people.pedestrian(seed, pose), x, z, yaw)
        self._place(people.cyclist(), -15.5, 19.5, -math.pi / 2, y=layout.ROAD_FLOOR + 0.04)
        self._place(people.dog(1), -24.0, 4.8, 1.2)
        self._place(people.cyclist(), -2.0, 15.5, -math.pi / 2, y=layout.ROAD_FLOOR + 0.04)
        self._place(people.rider(), 10.5, 8.5, 0.9)

        # palms and trees, shrubs and hedge
        for k, (x, z) in enumerate(((-72.0, 24.0), (-44.0, 24.5), (-6.0, 24.0), (14.0, 24.5), (46.0, 24.0), (-36.0, 8.0), (36.0, 9.0), (40.0, -14.0))):
            palm = self._place(vegetation.palm(k + 1, 8.0 + 2.0 * float(self.rng.random())), x, z, float(self.rng.random()) * 6.0)
            if 'sway' not in self.omit and k < 4:
                self._sway(palm, k)
        self._place(vegetation.tree(1), -36.0, -26.0)
        self._place(vegetation.tree(2), 34.0, -27.0)
        self._place(vegetation.hedge(60.0), -10.0, 29.5)
        planters = build.Kit()
        for k in range(0 if 'planters' in self.omit else 3):
            px = 15.0 + 2.4 * k
            gy = layout.ground_height(px, 9.2)
            planters.add(self.m['wood'], surfaces.moved(surfaces.block((1.9, 0.5, 0.7), repeat=0.6), (px, gy + 0.25, 9.2)))
            planters.add(self.m['soil'], surfaces.moved(surfaces.block((1.74, 0.06, 0.54), repeat=0.4), (px, gy + 0.52, 9.2)))
            for dx in (-0.95, 0.95):
                planters.add(self.m['galvanised'], build.tube((px + dx, gy + 0.02, 8.85), (px + dx, gy + 0.56, 8.85), 0.03, 6), build.tube((px + dx, gy + 0.02, 9.55), (px + dx, gy + 0.56, 9.55), 0.03, 6))
            for dz in (-0.36, 0.36):
                planters.add(self.m['galvanised'], build.tube((px - 0.95, gy + 0.56, 9.2 + dz), (px + 0.95, gy + 0.56, 9.2 + dz), 0.025, 6))
            self._place(vegetation.shrub(k, 0.3 + 0.1 * float(self.rng.random())), px, 9.2, float(self.rng.random()) * 6.0, y=gy + 0.54)
            for name in ('flower_pink', 'flower_yellow', 'flower_white'):
                blooms = []
                for _ in range(10):
                    fx, fz = px + float(self.rng.uniform(-0.8, 0.8)), 9.2 + float(self.rng.uniform(-0.25, 0.25))
                    blooms.append(surfaces.moved(surfaces.sphere(0.03, 6), (fx, gy + 0.6 + float(self.rng.uniform(0.0, 0.18)), fz)))
                planters.add(self.m[name], *blooms)
        for x, z, colour in ((-14.6, -10.9, 'umbrella_red'), (30.4, layout.KERB_FAR + 1.5, 'umbrella_blue'), (31.6, layout.KERB_FAR + 1.7, 'umbrella_black'),
                             (-5.6, -2.6, 'umbrella_yellow')) if 'people' not in self.omit else ():
            # an umbrella over a standing figure: a pole from the hand, a dome and a rim
            gy = layout.ground_height(x, z)
            planters.add(self.m['steel_dark'], build.tube((x + 0.05, gy + 1.25, z), (x + 0.05, gy + 2.15, z), 0.01, 5))
            planters.add(self.m[colour], build.dome(0.62, 14, (x + 0.05, gy + 2.1, z)))
        self.children += planters.shapes()
        if 'litter' not in self.omit:
            self._litter()

        # street furniture: poles with wires, traffic lights at the crossing, a shelter, bins, cones, tyres and a vending machine
        poles = [(float(x), layout.KERB_FAR + 5.0) for x in np.arange(-72.0, 80.0, 36.0)]
        for x, z in poles:
            self._place(props.pole_with_wires(), x, z, 0.0)
        for number, ((x0, z0), (x1, z1)) in enumerate(zip(poles, poles[1:])):
            for dy, dz in (((8.4, 0.0),) if number % 2 else ((8.4, -0.3), (7.7, 0.25))):
                span = props.cable_span((x0, dy, z0 + dz), (x1, dy, z1 + dz), 1.4, radius=0.004)
                self.children.append(span)
        fittings = build.Kit()
        for number, (x, z) in enumerate(poles):
            for dz in (-0.3, 0.25):
                fittings.add(self.m['ceramic'], surfaces.moved(surfaces.cylinder(0.05, 0.22, 8), (x, 8.3, z + dz)))
            if number == 1:
                fittings.add(self.m['steel_grey'], surfaces.moved(surfaces.cylinder(0.3, 0.8, 14), (x, 7.0, z - 0.5)))
                fittings.add(self.m['galvanised'], surfaces.moved(surfaces.cylinder(0.31, 0.06, 14), (x, 7.43, z - 0.5)))
        self.children += fittings.shapes()
        self._place(props.traffic_light(2), -14.6, layout.KERB_NEAR - 0.5, math.pi)
        self._place(props.traffic_light(2), -14.6, layout.KERB_FAR + 0.5, 0.0)
        self._place(props.bus_shelter(), 31.0, layout.KERB_FAR + 1.8, 0.0)
        self._place(props.bench(), 27.0, layout.KERB_FAR + 2.4, 0.0)
        self._place(props.vending_machine(), -7.5, SHOP_FRONT, 0.0)
        self._place(props.bench(), -17.0, SHOP_FRONT + 0.3, 0.0)
        self._place(props.trash_can(), -11.5, SHOP_FRONT + 0.3, 0.0)
        self._place(props.fire_hydrant(), -2.6, 8.2, 0.0)
        self._place(props.newspaper_box(), -3.5, SHOP_FRONT + 0.2, 0.0)
        self._place(props.security_floodlight(), -4.0, SHOP_FRONT, 0.0, y=layout.ground_height(-4.0, SHOP_FRONT) + 3.3)
        for k in range(4):
            self._place(props.traffic_cone(), 12.0 + 1.1 * k, -6.0, 0.0)
        self._place(props.tyre_stack(5), 10.0, -11.6, 0.4)
        self._place(props.tyre_stack(3), 11.4, -11.7, 0.0)
        self._place(props.tyre_stack(6), 24.5, -11.8, 1.0)
        self._place(props.dumpster(), 29.5, -20.0, 0.5)
        self._place(props.pallet_stack(), 28.0, -14.0, 0.2)
        for k in range(3):
            self._place(props.bollard(), 22.0 + 1.0 * k, 10.8, 0.0)

    def _drive(self, car: Any, lane_z: float, x_from: float, x_to: float, seconds: float) -> None:
        """A car along the road from ``x_from`` to ``x_to`` over ``seconds``, on routes, nose along its way."""
        yaw = -math.pi / 2 if x_to > x_from else math.pi / 2
        car.rotation = _yaw(yaw)
        y = layout.ROAD_FLOOR + 0.03
        car.translation = (x_from, y, lane_z)
        clock = basenodes.TimeSensor(cycleInterval=seconds, loop=True)
        mover = basenodes.PositionInterpolator(key=[0.0, 1.0], keyValue=[(x_from, y, lane_z), (x_to, y, lane_z)])
        self._pool(car)
        self.routes += [(clock, 'fraction_changed', mover, 'set_fraction'), (mover, 'value_changed', car, 'set_translation')]
        self.children += [car, clock, mover]
        self.moving = getattr(self, 'moving', []) + [car]

    # -- what lights the scene --------------------------------------------------------
    def light_counts(self, threshold: float = LIGHT_THRESHOLD) -> dict[str, int]:
        """How many lights the scene has: the light nodes (each asset's included) and the lights its emissive shapes become.

        An emissive shape is a light where its brightest emissive channel (colour times strength, linear) is at least ``threshold``;
        the scene's own shapes, made in world space, are counted by their boxes as the pass counts them
        (:func:`~OpenGLContext.passes.webgpuemitters.emitters_of`), and an asset's glowing parts by the lights the asset lists.
        """
        from OpenGLContext.passes import webgpuemitters  # noqa: PLC0415 only the count needs the pass's arithmetic

        nodes = [node for node in self.children if isinstance(node, (basenodes.PointLight, basenodes.SpotLight, basenodes.DirectionalLight))]
        for node in self.children:
            nodes += list(getattr(node, 'lights', ()))
        centres, halves, colours = [], [], []
        for node in self.children:
            if not isinstance(node, basenodes.Shape):
                continue
            material = getattr(node.appearance, 'material', None)
            mesh = node.geometry
            if material is None or getattr(mesh, 'positions', None) is None or not hasattr(material, 'emissiveStrength'):
                continue
            colour = np.asarray(material.emissiveColor, 'f8') * float(material.emissiveStrength)
            if colour.max() < threshold or len(mesh.positions) == 0:
                continue
            low, high = mesh.positions.min(axis=0), mesh.positions.max(axis=0)
            centres.append((low + high) / 2.0)
            halves.append((high - low) / 2.0)
            colours.append(colour)
        emitted = 0
        if centres:
            found = webgpuemitters.emitters_of(np.tile(np.identity(4), (len(centres), 1, 1)), np.asarray(centres), np.asarray(halves),
                                               np.asarray(colours), threshold)
            emitted = 0 if found is None else len(found.position)
        return {'nodes': len(nodes), 'emissive shapes': len(centres), 'emissive lights': emitted, 'total': len(nodes) + emitted}

    def _litter(self) -> None:
        """Paper, leaves and cigarette ends strewn over the forecourt, each a flat piece lying on the ground, merged by kind."""
        kinds = (('paint_white', (0.07, 0.09), 80), ('leaf_brown', (0.06, 0.1), 140), ('leaf_green', (0.05, 0.08), 80), ('butt', (0.02, 0.06), 40))
        kit = build.Kit()
        for name, (low, high), count in kinds:
            pieces = []
            for _ in range(count):
                x, z = float(self.rng.uniform(-34.0, 34.0)), float(self.rng.uniform(-18.0, 10.0))
                size = float(self.rng.uniform(low, high))
                piece = surfaces.block((size, 0.004, size * float(self.rng.uniform(0.5, 1.2))))
                pieces.append(build.turned(piece, yaw=float(self.rng.uniform(0, 6.28)), at=(x, layout.ground_height(x, z) + 0.004, z)))
            kit.add(self.m[name], *pieces)
        self.children += kit.shapes(cast_shadow=False)

    def _sway(self, palm: Any, number: int) -> None:
        """Rock the outer fronds of ``palm`` a few degrees about a horizontal axis on one ``TimeSensor`` and an ``OrientationInterpolator`` each.

        The crowns stay in the pass's store, and a rock writes their place and nothing else."""
        if not hasattr(self, 'wind'):
            self.wind = basenodes.TimeSensor(cycleInterval=7.0, loop=True)
            self.children.append(self.wind)
        for index, name in enumerate(('crown.outer',)):
            crown = palm.named.get(name)
            if crown is None:
                continue
            self._pool(crown)
            tilt = 0.035 - 0.008 * index
            axis = (math.cos(number), 0.0, math.sin(number))
            rock = basenodes.OrientationInterpolator(key=[0.0, 0.5, 1.0], keyValue=[(*axis, -tilt), (*axis, tilt), (*axis, -tilt)])
            self.routes += [(self.wind, 'fraction_changed', rock, 'set_fraction'), (rock, 'value_changed', crown, 'set_rotation')]
            self.children.append(rock)

    @staticmethod
    def _pool(node: Any) -> None:
        """Mark the static meshes under ``node`` as unique, which the Vulkan pass keeps in its pooled store and draws in a few calls.
        The shapes of an asset that moves stay in the store: a move writes the shape's place and nothing else."""
        for child in getattr(node, 'children', ()) or ():
            mesh = getattr(child, 'geometry', None)
            if mesh is not None and hasattr(mesh, 'static') and mesh.static:
                mesh.unique = True
            Showcase._pool(child)

    # -- the keys -------------------------------------------------------------------
    WETNESS: ClassVar[tuple[tuple[str, float, float], ...]] = (('dry', 0.0, 0.0), ('damp', 0.5, 0.18), ('wet', 0.95, 0.6))

    def press(self, key: str, definition: Any) -> str:
        """Apply ``key`` to the scene and ``definition``; a line saying what it now is, or an empty one for a key the scene does not use."""
        if key == 'r':
            self.weather.rainIntensity = 0.0 if self.weather.rainIntensity > 0.0 else 0.5
            return 'rain %s' % ('on' if self.weather.rainIntensity > 0.0 else 'off')
        if key == 'w':
            names = [name for name, _, _ in self.WETNESS]
            now = min(range(len(self.WETNESS)), key=lambda i: abs(self.WETNESS[i][1] - self.weather.wetness))
            name, wetness, puddles = self.WETNESS[(now + 1) % len(self.WETNESS)]
            self.weather.wetness, self.weather.puddles = wetness, puddles
            return 'surfaces %s (%s)' % (name, ', '.join(names))
        if key == 'f':
            definition.volumetricFog = not bool(definition.volumetricFog)
            return 'volumetric fog %s' % ('on' if definition.volumetricFog else 'off')
        if key in '[]':
            density = float(definition.volumetricFogDensity) * (0.6 if key == '[' else 1.6)
            definition.volumetricFogDensity = min(8.0, max(0.1, density))
            return 'haze density %.2g times' % definition.volumetricFogDensity
        if key == 'n':
            self.time = (self.time + 1) % len(TIMES)
            self.weather_sky.repaint()
            night = TIMES[self.time][1]
            self.moon.intensity = 0.8 * (1.0 - 0.5 * night)
            return 'time: %s' % TIMES[self.time][0]
        if key == 'c':
            steps = (0.0, 0.5, 1.0)
            now = min(range(len(steps)), key=lambda i: abs(steps[i] - self.weather.overcast))
            self.weather.overcast = steps[(now + 1) % len(steps)]
            self.weather_sky.sync()
            return 'cloud: %s' % ('clear', 'broken', 'overcast')[(now + 1) % len(steps)]
        if key == 'e':
            definition.emissiveLights = not bool(definition.emissiveLights)
            return 'emissive lights %s' % ('on' if definition.emissiveLights else 'off')
        if key == 's':
            definition.rayTracedShadows = not bool(definition.rayTracedShadows)
            return 'traced shadows %s' % ('on' if definition.rayTracedShadows else 'off')
        if key == 'g':
            definition.rayTracedReflections = not bool(definition.rayTracedReflections)
            return 'traced reflections %s' % ('on' if definition.rayTracedReflections else 'off')
        if key == 'o':
            definition.rayTracedOcclusion = not bool(definition.rayTracedOcclusion)
            return 'traced occlusion %s' % ('on' if definition.rayTracedOcclusion else 'off')
        if key == 'i':
            on = not bool(definition.rayTracedGI)
            definition.rayTracedGI = definition.screenSpaceGI = on
            return 'traced global illumination %s' % ('on' if on else 'off')
        if key == 'l':
            on = not any(light.on for lamp in self.lamps for light in lamp.lights)
            for lamp in self.lamps:
                for light in lamp.lights:
                    light.on = on
            return 'street lamps %s' % ('on' if on else 'off')
        if key == 't':
            modes = ('taa', 'taau', 'off')
            mode = str(definition.temporalAA)
            definition.temporalAA = modes[(modes.index(mode) + 1) % 3] if mode in modes else modes[0]
            return 'temporal anti-aliasing: %s' % definition.temporalAA
        if key == 'p':
            bump = 0.07 * (1 + int(self.rng.integers(3)))
            self.signs.set_prices(tuple((name, '%.2f' % (float(price) + bump)) for name, price in signs.FUELS))
            return 'prices changed'
        return ''

    @classmethod
    def help(cls) -> str:
        """The keys, one to a line."""
        return '\n'.join('  %s -- %s' % item for item in cls.KEYS.items())


#: The z of the shop's front.
SHOP_FRONT = station.SHOP[3] + 0.2
