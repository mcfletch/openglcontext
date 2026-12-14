"""The bridge scene: a street and a canal in full sun, with a highway on piers over them.  No GL.

:class:`Bridge` builds the scenegraph from the plan of :mod:`~OpenGLContext.bin.showcase.bridgeplan`, the deck and piers of
:mod:`~OpenGLContext.bin.showcase.viaduct`, the maps of :mod:`~OpenGLContext.bin.showcase.bridgemap`, the buildings of
:mod:`~OpenGLContext.bin.showcase.daytown` and the content of :mod:`~OpenGLContext.bin.showcase.assets`, and holds the nodes its keys change: the
sun, the sky, the haze and the weather.  The underside of the highway and the ground beneath it are not reached by the sun; what lights them is
what the sun lights beside them, which is what ``rayTracedGI`` gathers.  :meth:`Bridge.press` applies a key to those nodes and to the context's definition.
"""
from __future__ import annotations

import math
from collections.abc import Iterable
from typing import Any, ClassVar

import numpy as np

from OpenGLContext.bin.showcase import (
    bridgedecals, bridgedress, bridgeflora, bridgemap, bridgeplan, bridgeplanting, bridgewalks, build, daytown, flatten, textures, viaduct)
from OpenGLContext.bin.showcase.cast import Cast, routes_of
from OpenGLContext.bin.showcase.materials import LIGHT_THRESHOLD, Materials, paint
from OpenGLContext.scenegraph import basenodes, dusksky, surfaces
from OpenGLContext.scenegraph.fog import Fog
from OpenGLContext.scenegraph.water import BREEZE, water_surface
from OpenGLContext.scenegraph.weather import Weather

__all__ = ['Bridge', 'CLOTH_ALBEDO', 'SITTERS', 'SKY_WIDTH', 'SUN_AZIMUTH', 'TIMES', 'texture_peak']

#: The sun's height in degrees for each time of day the ``n`` key steps through.
TIMES: tuple[tuple[str, float], ...] = (('noon', 54.0), ('afternoon', 40.0), ('late afternoon', 24.0))
#: The sun's azimuth in degrees from -z toward +x: it stands over the street's west end, a little toward the canal.
SUN_AZIMUTH = 250.0
#: The panorama's width in pixels.
SKY_WIDTH = 2048
#: The street runs from -EXTENT to EXTENT along x.
EXTENT = 150.0
#: The ground, the canal and the quay run to this x each way, beyond the street's textured length.
REACH = 900.0
#: The benches that have someone sitting on them: the index in :func:`~OpenGLContext.bin.showcase.bridgeplan.benches` and the roster figure.
SITTERS = ((5, 8), (7, 14))
#: The brightest a figure's cloth and skin may be, as the 95th percentile of the linear colour of the material's texture: a texture whose brightest places are above this wears a
#: factor that brings them to it, since the full sun on a white shirt or a pale coat is white on the screen, with a halo of bloom.
CLOTH_ALBEDO = 0.4
#: The sun's radiance as a directional light, linear, and its colour.
#: The width of a carriageway's surface, between the parapets' feet.
HIGHWAY_WIDTH = 9.9
#: The viewpoints' field of view in radians.
FIELD_OF_VIEW = 1.0
SUN_INTENSITY = 8.5
SUN_COLOUR = (1.0, 0.93, 0.80)
_UP = (0.0, 1.0, 0.0)


#: The canal's water: a hand's-breadth ripple on a few centimetres of swell that breaks up what it reflects, a body of green-brown silt that takes the blue out of
#: what is under it within a metre or two, and slicks, floating litter and lines of foam that drift with a slow current along the canal.
CANAL = BREEZE.varied(name='canal', amplitude=0.035, wavelength=1.3, speed=0.8, steepness=BREEZE.steepness * 1.5, ripple=0.3, flow=(0.12, 0.0), caustics=0.6,
                      bodyVisibility=1.2, bodyColor=(0.017, 0.018, 0.007), bodyAbsorption=(0.75, 0.5, 1.15), oil=0.2, litter=0.8, scum=0.8)


def texture_peak(image: Any) -> float:
    """The 95th percentile of the linear colour (the mean of red, green and blue) of ``image``, a measure of how bright its bright places are."""
    small = image.convert('RGB').resize((128, 128))
    return float(np.percentile(np.mean((np.asarray(small, 'f4') / 255.0) ** 2.2, axis=2), 95))


def _yaw(angle: float) -> tuple[float, float, float, float]:
    return (0.0, 1.0, 0.0, angle)


class Bridge:
    """The scene's nodes and what each key does to them; builds the whole scene on construction.

    ``detail`` scales the resolution of the generated maps (1.0 is the shipped one), ``seed`` varies what is scattered, ``traffic`` leaves out the cars and bicycles that move,
    ``omit`` leaves out parts for measuring them (``'people'``, ``'skyline'``, ``'palms'``, ``'highway'``, ``'flora'``, ``'dress'``, ``'facades'``, ``'films'``) and ``time`` is the index into :data:`TIMES` to start at.
    """

    KEYS: ClassVar[dict[str, str]] = {
        'i': 'traced global illumination on and off',
        'p': 'the reference path trace of the bounce light on and off',
        'n': 'time of day: noon, afternoon, late afternoon',
        's': 'traced shadows on and off',
        'g': 'traced reflections on and off',
        'o': 'traced occlusion on and off',
        'f': 'volumetric fog on and off',
        '[': 'a thinner haze',
        ']': 'a thicker haze',
        'w': 'wetness: dry, damp, wet',
        't': 'temporal anti-aliasing: taa, taau, off',
        'e': 'exposure down and up',
    }

    def __init__(self, detail: float = 1.0, seed: int = 1, *, traffic: bool = True, omit: Iterable[str] = (), time: int = 0, towers: int = 16) -> None:
        from OpenGLContext.scenegraph.hdrbackground import HDRBackground

        self.detail = detail
        self.seed = seed
        self.traffic = traffic
        self.omit = frozenset(omit)
        self.rng = np.random.default_rng(seed)
        self.m = Materials()
        self.time = time % len(TIMES)
        self.plan = bridgeplan.VIADUCT
        self.weather = Weather(wetness=0.12, puddles=0.0, rainIntensity=0.0, windDirection=(1.0, 0.0, 0.3), windSpeed=2.0, clock=-1.0)
        self.fog = Fog(color=(0.72, 0.80, 0.92), extinction=0.0014, anisotropy=0.55, ambientIntensity=0.12, heightFalloff=0.012,
                       aerialPerspective=1.0, aerialDistanceScale=1.0, hazeSource='sky')
        #: Where the camera paths put the eye, which plants and the tufts of the lawn keep clear of or come near.
        self.eyes = bridgeplanting.eye_samples(bridgeplan.PATH_NAMES)
        self.routes: list[tuple[Any, str, Any, str]] = []
        self.placed: list[Any] = []
        self.moving: list[Any] = []
        self._dull: dict[Any, Any] = {}
        self._toned: dict[int, Any] = {}
        #: The assets that are people, placed.
        self.figures: list[Any] = []
        #: The seated figures, each with the bench it sits on.
        self.seated: list[tuple[Any, bridgeplan.Bench]] = []
        self._skies: dict[int, Any] = {}
        self.sky = HDRBackground(image=self._panorama(self.time), exposure=1.0)
        self.sun = basenodes.DirectionalLight(direction=tuple(float(v) for v in -self.sun_toward()), color=SUN_COLOUR, intensity=SUN_INTENSITY, shadows=True)
        self.children: list[Any] = [
            basenodes.NavigationInfo(headlight=False, type=['WALK', 'ANY'], speed=3.0, avatarSize=[0.4, 1.7, 0.5]),
            self.viewpoint('underpass', 0.0),
            self.sky, self.sun, self.weather, self.fog]
        self._materials()
        self._terrain()
        self._canal()
        if 'highway' not in self.omit:
            self._viaduct()
        self._quay()
        self._buildings(towers)
        self._populate()
        self._planting()
        #: The people, animated: standing, talking, sitting and walking the lines of :data:`~OpenGLContext.bin.showcase.bridgewalks.WALKS`.
        self.cast = Cast(routes_of(bridgewalks.WALKS),
                         ground=lambda x, z: np.array([bridgeplan.ground_height(float(v)) for v in z]))
        self.cast.adopt(self.placed + self.moving)
        self.children += flatten.flatten([asset for asset in self.placed if asset not in self.cast.moving])

    def start(self, context: Any) -> None:
        """Step the people each frame on ``context``, posed on its device and by what its camera sees."""
        self.cast.start(context)

    def settle(self, seconds: float = 0.0, eye: Any = None) -> int:
        """Run the people to ``seconds`` and pose each where it has got to, for a still or a test; the number posed."""
        return self.cast.settle(seconds, eye=eye)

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
                                                      sun_elevation=TIMES[step][1], cloud=0.3, haze=0.25, brightness=1.0, stars=False)
        return self._skies[step]

    @staticmethod
    def viewpoint(name: str, seconds: float = 0.0) -> Any:
        """A ``Viewpoint`` at the eye of the camera path ``name`` at ``seconds``, facing what the path looks at."""
        from OpenGLContext.bin.showcase.main import path_file  # noqa: PLC0415 the path files are the command's
        from OpenGLContext.viewer.camerapath import CameraPath  # noqa: PLC0415 only the viewpoint needs it

        eye, yaw, pitch = CameraPath.read(path_file(name)).pose_at(seconds)
        return Bridge._facing(eye, yaw, pitch, name)

    @staticmethod
    def look_from(eye: tuple[float, float, float], target: tuple[float, float, float], description: str = '') -> Any:
        """A ``Viewpoint`` at ``eye`` facing ``target``."""
        from OpenGLContext.viewer.camerapath import CameraPath  # noqa: PLC0415 only the viewpoint needs it

        position, yaw, pitch = CameraPath([eye, eye], 1.0, look=[target, target]).pose_at(0.0)
        return Bridge._facing(position, yaw, pitch, description)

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
        m, add, px = self.m, self.m.add, self._px
        concrete = lambda maps, **f: surfaces.pbr_material(maps, relief=2.0, roughness=1.0, metallic=0.0, **f)  # noqa: E731 one call shape for them all
        add('soffit', concrete(bridgemap.weathered_concrete((7.2, 7.2), px(40.0), 1, streaks='u', dirt=0.55, efflorescence=0.7)))
        add('soffit_b', concrete(bridgemap.weathered_concrete((7.2, 7.2), px(40.0), 2, streaks='u', dirt=0.4, colour=(0.5, 0.48, 0.45), efflorescence=0.4)))
        add('deck_side', concrete(bridgemap.weathered_concrete((7.2, 7.2), px(32.0), 3, streaks='v', dirt=0.7, foot=0.0)))
        add('pier', concrete(bridgemap.weathered_concrete((4.8, 4.8), px(40.0), 4, streaks='v', dirt=0.4, foot=0.3, moss=0.12)))
        add('cap', concrete(bridgemap.weathered_concrete((4.8, 4.8), px(40.0), 5, streaks='v', dirt=0.6, efflorescence=0.8)))
        add('highway', surfaces.pbr_material(bridgemap.highway_asphalt(HIGHWAY_WIDTH, 24.0, px(30.0)), relief=1.5, roughness=1.0, metallic=0.0))
        add('paving', concrete(bridgemap.paving((4.0, 4.0), px(56.0), 41, colour=(0.47, 0.44, 0.39))))
        add('paving_b', concrete(bridgemap.paving((4.0, 4.0), px(56.0), 42, colour=(0.45, 0.43, 0.39))))
        add('lawn', concrete(bridgemap.grass_lawn((8.0, 8.0), px(40.0), 51)))
        add('ashlar', concrete(bridgemap.ashlar((5.4, 5.4), px(48.0), 61)))
        add('ashlar_wet', concrete(bridgemap.ashlar((5.4, 5.4), px(40.0), 62, colour=(0.34, 0.38, 0.29))))
        add('bed', concrete(bridgemap.canal_bed((8.0, 8.0), px(20.0), 71)))
        add('wall_waterline', concrete(bridgemap.canal_wall((5.4, 1.0), px(64.0), 81, waterline=0.6)))
        add('wall_deep', concrete(bridgemap.ashlar((5.4, 5.4), px(24.0), 82, colour=(0.12, 0.15, 0.08))))
        add('roof_tar', paint((0.09, 0.09, 0.095), 0.9))
        add('barrier', surfaces.pbr_material(textures.concrete_plain(512, 7, (0.56, 0.55, 0.52)), roughness=1.0, metallic=0.0))
        add('bearing', paint((0.02, 0.02, 0.022), 0.9))
        add('pipe', paint((0.32, 0.34, 0.33), 0.5, 0.4))
        add('joint_steel', surfaces.pbr_material(surfaces.brushed_metal(256, (0.32, 0.24, 0.18), 0.5), roughness=1.0, metallic=1.0))
        add('girder', concrete(bridgemap.weathered_concrete((4.8, 4.8), px(40.0), 8, streaks='v', dirt=0.5, efflorescence=0.5)))
        add('cable', paint((0.012, 0.012, 0.014), 0.6))
        add('lamp_lens', paint((0.62, 0.63, 0.6), 0.25))
        add('boat_blue', paint((0.04, 0.12, 0.26), 0.4, 0.0, clearcoat=0.3))
        add('boat_red', paint((0.28, 0.04, 0.03), 0.4, 0.0, clearcoat=0.3))
        add('wood_boat', surfaces.pbr_material(surfaces.wood(256, colour=(0.42, 0.27, 0.13)), roughness=1.0, metallic=0.0))
        add('barge_hull', surfaces.pbr_material(textures.grimy_wall((0.035, 0.09, 0.07), 512, 41), roughness=1.0, metallic=0.0))
        add('barge_cabin', surfaces.pbr_material(textures.grimy_wall((0.56, 0.52, 0.42), 512, 42), roughness=1.0, metallic=0.0))
        add('barge_roof', paint((0.05, 0.12, 0.09), 0.5, 0.2))
        add('barge_glass', paint((0.012, 0.016, 0.02), 0.05))
        add('barge_trim', paint((0.55, 0.55, 0.5), 0.5))
        add('planter', surfaces.pbr_material(textures.grimy_wall((0.3, 0.12, 0.07), 256, 43), roughness=1.0, metallic=0.0))
        add('foam', bridgedress.decal_material(bridgedecals.wake(4), 0.9))
        add('rail_steel', surfaces.pbr_material(surfaces.brushed_metal(256, (0.62, 0.64, 0.66), 0.4), roughness=1.0, metallic=1.0))
        add('lamp_post', paint((0.05, 0.06, 0.06), 0.4, 0.6))
        m['galvanised']  # noqa: B018 made now so the first use is not a pause

    # -- the ground --------------------------------------------------------------------
    def _strip(self, material: Any, points: list[tuple[float, float]], repeat: tuple[float, float], *, x0: float = -REACH, x1: float = REACH) -> Any:
        """A strip of ground along x between the (z, y) ``points``, which run toward +z, wearing ``material`` at ``repeat`` metres."""
        z0 = points[0][0]
        geometry = build.profile_strip([(z - z0, y) for z, y in points], x0, x1, z0, repeat=repeat)
        return build.static_shape(geometry, material)

    def _terrain(self) -> None:
        plan = bridgeplan
        nodes: list[Any] = []
        top = plan.KERB
        # pavements: the plaza under the highway and the walk north of the street, the promenade, the quay
        nodes.append(self._strip(self.m['paving'], [(-REACH, top), (plan.STREET[0], top)], (4.0, 4.0)))
        nodes.append(self._strip(self.m['paving_b'], [(plan.PROMENADE[0], top), (plan.PROMENADE[1], top)], (4.0, 4.0)))
        nodes.append(self._strip(self.m['paving'], [(plan.QUAY[0], top), (REACH, top)], (4.0, 4.0)))
        # the street, laid in patches of one length with the paint continuing across them
        z0, z1 = plan.STREET[0] + 0.08, plan.STREET[1] - 0.08
        patch = 32.0
        count = int(round(2.0 * EXTENT / patch))
        for index in range(count):
            x0 = -EXTENT + index * patch
            crosswalks = [c for c in (-44.0, 52.0) if x0 <= c < x0 + patch - 3.2]
            manholes = [mh for mh in ((-70.0, 3.2), (-3.0, 7.4), (30.0, 3.0)) if x0 <= mh[0] < x0 + patch]
            maps = textures.asphalt_road(patch, z1 - z0, self._px(44.0), 11 + index, x0=x0, crosswalks=crosswalks, manholes=manholes, chips=0.09, tone=3.0)
            material = surfaces.pbr_material(maps, relief=1.6, roughness=1.0, metallic=0.0)
            geometry = build.profile_strip([(0.0, 0.0), (z1 - z0, 0.0)], x0, x0 + patch, z0, repeat=(patch, z1 - z0))
            nodes.append(build.static_shape(geometry, material))
        # beyond the textured street the asphalt is one map repeated
        for x0, x1 in ((-REACH, -EXTENT), (EXTENT, REACH)):
            nodes.append(self._strip(self.m['ground'], [(z0, 0.0), (z1, 0.0)], (16.0, 16.0), x0=x0, x1=x1))
        # kerbs at the street's two edges
        kerbs = build.Kit()
        for z, face in ((plan.STREET[0], 1.0), (plan.STREET[1], -1.0)):
            kerbs.add(self.m['kerb'], surfaces.moved(surfaces.block((2.0 * REACH, plan.KERB, 0.3), repeat=2.0), (0.0, plan.KERB / 2.0, z - face * 0.15 + 0.0)))
        nodes += kerbs.shapes()
        # the grass bank and the canal bed
        nodes += self._lawn()
        nodes.append(self._strip(self.m['bed'], [(plan.BANK_TOP[1], plan.WATER_LEVEL), (3.0, plan.BED), (plan.QUAY_EDGE, plan.BED)], (8.0, 8.0)))
        # a stone edge between the promenade and the grass
        edge = build.Kit()
        edge.add(self.m['kerb'], surfaces.moved(surfaces.block((2.0 * REACH, 0.3, 0.3), repeat=2.0), (0.0, 0.0, plan.PROMENADE[1] + 0.1)))
        nodes += edge.shapes()
        self.children += nodes

    #: The grass bank's profile, (z, y): from the promenade's edge down to the water.
    BANK: ClassVar[tuple[tuple[float, float], ...]] = ((bridgeplan.BANK_TOP[0], bridgeplan.KERB), (-6.0, 0.0), (-3.5, -0.5), (-1.0, -1.7),
                                                      (bridgeplan.BANK_TOP[1], bridgeplan.WATER_LEVEL))
    #: The lawn's one map runs from -LAWN_REACH to LAWN_REACH along x; the bank beyond it wears the repeating map.
    LAWN_REACH = 72.0

    def _lawn(self) -> list[Any]:
        """The grass bank: a mesh cut in squares of a metre whose vertices carry the lawn's colour (patches of lush, yellowed and straw grass, trodden earth where three desire
        paths cross it to the water), wearing a tile of turf that repeats every 1.6 m, so the near ground has the detail of blades and the far ground does not repeat."""
        bank = list(self.BANK)
        knots = [z for z, _ in bank]
        runs = np.concatenate([[0.0], np.cumsum([math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(bank, bank[1:])])])
        length = float(runs[-1])
        reach = self.LAWN_REACH
        picture = bridgeflora.lawn_maps((2.0 * reach, length), 6.0, 51, edge=0.5, paths=((0.34, 0.8), (0.58, 0.7), (0.81, 0.9)), worn=0.4, specks=False)
        field = bridgeflora.LawnField(picture, -reach, reach, length)
        tile = bridgeflora.lawn_detail_maps(int(1024 * max(0.5, self.detail)), 1.6)
        mean = field.picture.reshape(-1, 3).mean(axis=0)
        material = surfaces.pbr_material(tile, relief=6.0, roughness=1.0, metallic=0.0, baseColor=tuple(float(v) for v in mean / float(tile.base.mean())))

        shade = bridgeplanting.shade_span()

        def colour(x: np.ndarray, z: np.ndarray) -> np.ndarray:
            lit: np.ndarray = field.at(x, np.interp(z, knots, runs)) * bridgeplanting.shade_lift(x, shade)
            return lit

        self.lawn_colour = colour
        nodes = []
        for x0, x1, step in ((-REACH, -reach, 30.0), (-reach, reach, 1.0), (reach, REACH, 30.0)):
            geometry = build.profile_grid([(z - knots[0], y) for z, y in bank], x0, x1, knots[0], repeat=1.6, step=step, origin=0.0)
            vertex = colour(geometry.positions[:, 0], geometry.positions[:, 2]) / mean
            nodes.append(build.static_shape(geometry, material, colors=np.concatenate([vertex, np.ones((len(vertex), 1))], axis=1).astype('f')))
        return nodes

    def _canal(self) -> None:
        plan = bridgeplan
        style = CANAL.varied(oil=0.0, litter=0.0, scum=0.0) if 'films' in self.omit else CANAL
        sheet = water_surface(-REACH, REACH, plan.BANK_TOP[1] - 0.3, plan.QUAY_EDGE + 0.05, level=plan.WATER_LEVEL, resolution=257, style=style, on_gpu=True)
        self.water = basenodes.Shape(geometry=sheet, appearance=sheet.appearance)
        self.sheet = sheet
        self.children.append(self.water)

    # -- the highway -------------------------------------------------------------------
    def _viaduct(self) -> None:
        plan = self.plan
        z0, z1 = plan.length
        body, surface, barriers, steel, joints, rails, pipes = (build.Kit() for _ in range(7))
        decks = build.Kit()
        for number, (x0, x1) in enumerate(plan.carriageways):
            outline = viaduct.deck_outline(x0, x1, plan.soffit, plan.top, plan.wing, plan.tip)
            decks.add(self.m['soffit' if number == 0 else 'soffit_b'], viaduct.prism_along_z(outline, z0, z1, uv=7.2))
            surface.add(self.m['highway'], build.grid_surface(x0 + 0.3, x1 - 0.3, z0, z1, lambda x, z: plan.top + 0.02, step=140.0, repeat=(HIGHWAY_WIDTH, 24.0)))
            for edge, side in ((x0, 1.0), (x1, -1.0)):
                # a concrete parapet along each edge, and a steel rail on top of the outer one
                lip = [(0.0, 0.0), (0.42 * side, 0.0), (0.34 * side, 0.32), (0.2 * side, 0.85), (0.0, 0.85)]
                barriers.add(self.m['barrier'], viaduct.prism_along_z([(edge + x, plan.top + y) for x, y in lip], z0, z1, uv=2.0))
            posts, rail = viaduct.guard_rail(x0 + 0.2 if number == 0 else x1 - 0.2, plan.top + 0.85, z0, z1, spacing=4.0)
            steel.add(self.m['rail_steel'], *posts, *rail)
            # the collector pipe under the flat soffit, hung from it
            x_pipe = 0.5 * (x0 + x1)
            pipes.add(self.m['pipe'], build.tube((x_pipe, plan.soffit - 0.14, z0), (x_pipe, plan.soffit - 0.14, z1), 0.1, 10))
        # lamp standards in the slot, and the expansion joints across the soffit at each pier
        for z in np.arange(z0 + 8.0, z1 - 4.0, 24.0):
            steel.add(self.m['lamp_post'], build.tube((0.0, plan.top, float(z)), (0.0, plan.top + 9.0, float(z)), 0.12, 8))
        for z in plan.bents:
            for x0, x1 in plan.carriageways:
                joints.add(self.m['joint_steel'], viaduct.expansion_joint(x0 + 0.3, x1 - 0.3, plan.soffit - 0.01, z))
        for z in (z0 + 0.2, z1 - 0.2):
            for x0, x1 in plan.carriageways:
                joints.add(self.m['joint_steel'], viaduct.expansion_joint(x0 + 0.3, x1 - 0.3, plan.soffit - 0.01, z))
        piers, caps, bearings, footings = build.Kit(), build.Kit(), build.Kit(), build.Kit()
        for z in plan.bents:
            bent = viaduct.pier_bent(plan, z)
            piers.add(self.m['pier'], *bent.columns)
            caps.add(self.m['cap'], bent.cap)
            bearings.add(self.m['bearing'], *bent.bearings)
            footings.add(self.m['footing'], *bent.footings)
            # a down pipe beside each column, clipped to it, from the collector pipe to the ground
            for (x0, x1) in plan.carriageways:
                xc = 0.5 * (x0 + x1)
                pipes.add(self.m['pipe'], viaduct.down_pipe(xc, bridgeplan.ground_height(z), plan.soffit - 0.14, z + 1.3, 0.1))
                for h in (1.0, 2.8, 4.4):
                    pipes.add(self.m['steel_dark'], build.bar((xc, bridgeplan.ground_height(z) + h, z + 1.3), (xc, bridgeplan.ground_height(z) + h, z + 0.9), 0.04, 0.04))
        for kit in (decks, surface, barriers, steel, joints, pipes, piers, caps, bearings, footings):
            self.children += kit.shapes()
        if 'dress' not in self.omit:
            self.children += bridgedress.underside_shapes(self.m, plan, z0, z1)
            self.children += bridgedress.pier_decals(plan, self.seed, self.detail)

    # -- the quay and the promenade ----------------------------------------------------
    def _quay(self) -> None:
        """The quay: a wall of limestone with a wet course, its coping, and the steps, rings, bollards and boats of :mod:`~OpenGLContext.bin.showcase.bridgedress`."""
        plan = bridgeplan
        kit = build.Kit()
        wall = [(plan.BED, plan.WATER_LEVEL - 0.4, self.m['wall_deep'], 5.4), (plan.WATER_LEVEL - 0.4, plan.WATER_LEVEL + 0.6, self.m['wall_waterline'], 1.0),
                (plan.WATER_LEVEL + 0.6, plan.KERB + 0.2, self.m['ashlar'], 5.4)]
        for low, high, material, tile in wall:
            geometry = build.profile_strip([(0.0, low), (0.0, high)], -REACH, REACH, plan.QUAY_EDGE, repeat=(5.4, tile))
            self.children.append(build.static_shape(geometry, material))
        kit.add(self.m['galvanised'], *[surfaces.moved(surfaces.block((0.5, 0.04, 0.5)), (float(x), plan.KERB + 0.02, plan.QUAY_EDGE + 0.4)) for x in np.arange(-140.0, 141.0, 14.0)])
        kit.add(self.m['kerb'], surfaces.moved(surfaces.block((2.0 * REACH, 0.12, 0.7), repeat=2.0), (0.0, plan.KERB + 0.06, plan.QUAY_EDGE + 0.35)))
        self.children += kit.shapes()
        if 'dress' in self.omit:
            return
        rng = np.random.default_rng(self.seed + 7)
        self.children += bridgedress.quay_shapes(self.m, rng)
        level = plan.WATER_LEVEL
        runs = []
        x = -150.0
        while x < 150.0:
            length = float(rng.uniform(3.0, 9.0))
            runs.append((x, x + length, plan.QUAY_EDGE - 0.05, -float(rng.uniform(0.5, 1.1))))
            x += length + float(rng.uniform(1.5, 12.0))
        x = -150.0
        while x < 150.0:
            length = float(rng.uniform(3.0, 8.0))
            runs.append((x, x + length, plan.BANK_TOP[1] + 0.05, float(rng.uniform(0.4, 0.9))))
            x += length + float(rng.uniform(2.0, 14.0))
        self.children += bridgedress.rafts(level + 0.025, runs, self.seed, self.detail)
        for at, yaw, paint_name, length in (((-24.0, level - 0.24, 12.9), 0.03, 'boat_blue', 4.6), ((16.0, level - 0.24, 13.2), -0.05, 'boat_red', 4.2),
                                            ((-4.0, level - 0.24, 13.0), 3.1, 'boat_blue', 4.4)):
            self.children += bridgedress.skiff(self.m, at, yaw, length, paint_name)
        self.children += bridgedress.barge(self.m, (-60.0, level, 13.0))
        if self.traffic:
            self._launch()

    def _launch(self) -> None:
        """A launch that crosses the canal from east to west with a wake of foam behind it."""
        level = bridgeplan.WATER_LEVEL
        shapes = bridgedress.skiff(self.m, (0.0, level - 0.2, 0.0), math.pi, 5.2, 'boat_red')
        foam = build.static_shape(build.turned(bridgedress.wake_strip(18.0, 4.2, level + 0.025), math.pi), self.m['foam'], cast_shadow=False, alpha='MASK', cutoff=0.35, solid=False)
        launch = basenodes.Transform(children=[*shapes, foam])
        launch.translation = (90.0, 0.0, 6.5)
        clock = basenodes.TimeSensor(cycleInterval=30.0, loop=True)
        mover = basenodes.PositionInterpolator(key=[0.0, 1.0], keyValue=[(90.0, 0.0, 6.5), (-90.0, 0.0, 6.5)])
        self._pool(launch)
        self.routes += [(clock, 'fraction_changed', mover, 'set_fraction'), (mover, 'value_changed', launch, 'set_translation')]
        self.children += [launch, clock, mover]
        self.moving.append(launch)

    # -- buildings ---------------------------------------------------------------------
    def _buildings(self, towers: int) -> None:
        if 'skyline' in self.omit:
            return
        plan = bridgeplan
        gap = 0.5 * self.plan.width + 3.0
        old = () if 'facades' in self.omit else ('brick', 'brick_ochre', 'render_cream', 'render_terracotta', 'render_blue', 'stone')
        blocks = daytown.plan_row(11, plan.NORTH_FRONT, -1, -EXTENT, EXTENT, gap=gap, floors=(4, 8), styles=old)
        blocks += daytown.plan_row(12, plan.SOUTH_FRONT, 1, -EXTENT, EXTENT, gap=gap, floors=(4, 9), depth=24.0, styles=old)
        for row, far in ((13, -75.0), (14, 75.0)):
            blocks += daytown.plan_row(row, far, -1 if far < 0 else 1, -260.0, 260.0, gap=gap + 6.0, floors=(8, 18), depth=26.0, widths=(20.0, 40.0), styles=old + ('concrete',) if old else ())
        blocks += [t for t in daytown.plan_towers(15, towers, 260.0, 900.0, forward=0.0, spread=math.radians(150)) if abs(t.z) > 80.0 + t.depth / 2.0]
        self.town = daytown.DayTown(self.m, blocks, self.detail)
        self.children += self.town.nodes

    # -- what stands about -----------------------------------------------------------------
    def _daylight(self, node: Any) -> None:
        """Take the light nodes out of the asset under ``node`` and its glowing parts' glow: nothing is lit in full sun."""
        asset_lights = getattr(node, 'lights', None)
        if asset_lights is not None:
            node.lights = []
        node.children = [c for c in node.children if not isinstance(c, (basenodes.PointLight, basenodes.SpotLight, basenodes.DirectionalLight))]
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

    def _tone(self, node: Any) -> None:
        """Bring down the cloth of a figure whose texture's brightest places (:func:`texture_peak`) are above :data:`CLOTH_ALBEDO`, with a copy of the material that wears a factor."""
        for child in node.children:
            if isinstance(child, basenodes.Shape):
                material = getattr(child.appearance, 'material', None)
                image = getattr(getattr(material, 'baseTexture', None), 'image', None)
                if material is not None and image is not None and float(getattr(material, 'roughness', 0.0)) > 0.3:
                    mean = texture_peak(image)
                    if mean > CLOTH_ALBEDO:
                        key = id(child.appearance)
                        if key not in self._toned:
                            look = child.appearance.copy()
                            look.material = material.copy()
                            look.material.baseColor = tuple(float(v) * CLOTH_ALBEDO / mean for v in material.baseColor)
                            self._toned[key] = look
                        child.appearance = self._toned[key]
                        if getattr(child.geometry, 'appearance', None) is not None:
                            child.geometry.appearance = child.appearance
            elif isinstance(child, basenodes.Transform):
                self._tone(child)

    def _place(self, asset: Any, x: float, z: float, yaw: float = 0.0, y: float | None = None) -> Any:
        self._daylight(asset)
        if getattr(asset, 'model', None) is not None:
            self._tone(asset)
            self.figures.append(asset)
        asset.translation = (x, bridgeplan.ground_height(z) if y is None else y, z)
        asset.rotation = _yaw(yaw)
        self._pool(asset)
        self.children.append(asset)
        self.placed.append(asset)
        return asset

    def park(self, path: str, x: float, z: float, heading: float) -> Any:
        """Stand the glTF model at ``path`` on the ground at ``(x, z)``, its front (+Z) turned ``heading`` degrees about the
        vertical from +z; returns the node placed. The model's origin is taken to be where it meets the ground."""
        from OpenGLContext.loaders.gltf.loader import load_gltf  # noqa: PLC0415 only a parked model needs the loader

        holder = basenodes.Transform(children=[load_gltf(path).group])
        return self._place(holder, x, z, math.radians(heading))

    def _populate(self) -> None:
        from OpenGLContext.bin.showcase.assets import cars, lamps, people, props, vegetation

        plan = bridgeplan
        rng = self.rng
        # lamps along the north kerb and the quay, off in daylight
        for x in np.arange(-132.0, 134.0, 22.0):
            self._place(lamps.street_lamp('cobra', 8.6, lit=False), float(x) + 3.0, plan.STREET[0] - 1.0, math.pi)
            self._place(lamps.street_lamp('post', 4.5, lit=False), float(x) + 11.0, plan.QUAY[1] - 0.8, 0.0)
        # parked cars along the north kerb, facing along the street
        for x, kind, colour, seed in ((-96.0, 'sedan', '#2a3f7a', 1), (-82.0, 'suv', '#d8d8d0', 2), (-61.0, 'pickup', '#8a3b20', 3), (-50.0, 'sedan', '#a8a8ac', 4),
                                       (-19.0, 'suv', '#1d6b3c', 5), (-5.0, 'sedan', '#c8c0a0', 6), (21.0, 'police', '#e8e8ec', 7), (40.0, 'suv', '#5a5d66', 8),
                                       (64.0, 'sedan', '#9c1c26', 9), (88.0, 'pickup', '#d9b020', 10)):
            self._place(cars.car(kind, paint=colour, seed=seed, lights_on=False), x, plan.STREET[0] + 1.35, -math.pi / 2)
        # cars on the highway deck, stopped in a queue on one carriageway
        if 'highway' not in self.omit:
            for k, (kind, colour) in enumerate((('sedan', '#d9d9d9'), ('suv', '#303338'), ('sedan', '#7a1a1a'), ('pickup', '#ececec'), ('suv', '#2b4a6a'))):
                x = self.plan.carriageways[1][0] + 2.0 + 4.0 * (k % 3)
                self._place(cars.car(kind, paint=colour, seed=20 + k, lights_on=False), x, 8.0 + 9.0 * k, math.pi, y=self.plan.top + 0.03)
        if self.traffic:
            self._drive(cars.car('sedan', paint='#e0e0e0', seed=31, lights_on=False), -EXTENT, EXTENT, 34.0, plan.STREET[0] + 4.7)
            self._drive(cars.car('suv', paint='#b81e2d', seed=32, lights_on=False), EXTENT, -EXTENT, 38.0, plan.STREET[1] - 4.7)
        # people: on the promenade and the quay, under the highway, with umbrellas of shade nowhere
        if 'people' not in self.omit:
            spots = ((1, 'stand', -33.0, -8.0, 0.5), (2, 'wait', -27.0, -8.7, 2.5), (3, 'phone', -12.0, -8.0, 1.2), (4, 'walk', -1.5, -8.7, -1.6), (5, 'walk', 2.5, -8.0, 1.6),
                     (6, 'stand', 16.0, -8.7, 3.0), (7, 'phone', 25.0, -8.0, 0.2), (8, 'wait', 33.0, -8.7, 3.8), (9, 'walk', -18.0, -8.0, 1.6), (10, 'walk', 47.0, -10.0, -1.6),
                     (11, 'stand', -3.0, 18.5, 3.1), (12, 'walk', -14.0, 18.6, -1.6), (13, 'stand', 8.0, 19.2, 0.4), (3, 'walk', 20.0, 18.4, 1.5), (4, 'phone', 38.0, 19.0, 3.0),
                     (5, 'walk', -48.0, 18.4, 1.6), (6, 'stand', 55.0, 17.8, 2.8), (7, 'wait', -2.0, -26.0, 0.3), (8, 'walk', -22.0, -26.5, 1.6), (9, 'walk', 12.0, -26.4, -1.6),
                     (10, 'stand', 70.0, -26.0, 0.0))
            for seed, pose, x, z, yaw in spots:
                self._place(people.pedestrian(seed, pose), x, z, yaw)
            self._place(people.dog(1), -8.5, -8.6, 1.0)
            if self.traffic:
                for k, seconds in enumerate((44.0, 52.0)):
                    self._drive(people.cyclist(4 + k), EXTENT, -EXTENT, seconds, plan.STREET[1] - 1.0 - 0.4 * k, y=0.02)
        # palms, trees and shrubs on the bank, the promenade and the quay
        if 'palms' not in self.omit:
            for k, x in enumerate((-70.0, -52.0, -34.0, -22.0, 20.0, 34.0, 52.0, 66.0, 84.0, -88.0)):
                z = -3.5 - float(rng.random()) * 1.2
                height, turn = 8.5 + 2.5 * float(rng.random()), float(rng.random()) * 6.0
                if float(np.min(np.hypot(self.eyes[:, 0] - x, self.eyes[:, 2] - z))) > 2.5:
                    self._place(vegetation.palm(k + 1, height), x, z, turn)
            for k, x in enumerate((-60.0, -40.0, -25.0, 25.0, 41.0, 58.0, 75.0)):
                self._place(vegetation.palm(20 + k, 9.0 + 2.0 * float(rng.random())), x, plan.QUAY[0] + 3.4, float(rng.random()) * 6.0)
            for k, x in enumerate((-45.0, 64.0, 84.0)):
                self._place(vegetation.tree(k + 1, 7.0), x, plan.PROMENADE[1] - 1.0, float(rng.random()) * 6.0)
        # the quay and the pier on the promenade: bicycles locked to rails and a pier, people at the water
        for x, colour, yaw in ((-31.0, '#2a6a8a', 1.4), (-30.2, '#a82020', 1.7), (-17.5, '#d0a020', 1.5), (-5.0, '#2a7a4a', 1.6), (4.5, '#303338', 1.3)):
            self._place(props.bicycle(colour), x, plan.QUAY[0] + 1.2, yaw)
        self._place(props.bicycle('#8a3b20'), -7.4, -8.0, 0.4)
        if 'people' not in self.omit:
            for seed, pose, x, z, yaw in ((6, 'stand', -26.0, 16.7, 4.7), (7, 'walk', -12.0, 17.0, 1.55), (9, 'walk', 0.0, 19.8, -1.6)):
                self._place(people.pedestrian(seed, pose), x, z, yaw)
        # benches, bollards, bins, hydrants, shelters
        benches = bridgeplan.benches()
        for bench in benches:
            self._place(props.bench(), bench.x, bench.z, bench.yaw)
        if 'people' not in self.omit:
            for index, seed in SITTERS:
                figure = people.pedestrian(seed, 'sit')
                hips = bridgeplan.SIT_HIP
                if figure.model is not None:
                    hx, hy, hz = (float(v) for v in figure.model.humanoid.position('hips'))
                    hips = (-hx, hy, -hz)
                x, y, z = bridgeplan.seated_origin(benches[index], hips)
                self.seated.append((self._place(figure, x, z, benches[index].yaw, y=y), benches[index]))
        for x in (-20.0, 18.0, 46.0):
            self._place(props.trash_can(), x, plan.PROMENADE[1] - 0.5, 0.0)
        self._place(props.fire_hydrant(), -38.0, plan.STREET[0] - 0.8, 0.0)
        self._place(props.bus_shelter(), 62.0, plan.STREET[0] - 1.9, math.pi)
        for k in range(8):
            self._place(props.bollard(), -135.0 + k * 3.0, plan.PROMENADE[0] + 0.8, 0.0)
        self._place(props.traffic_light(2), -44.0, plan.STREET[1] + 0.5, 0.0)
        self._place(props.road_sign('stop'), 40.0, plan.STREET[1] + 0.8, 0.0)

    def _planting(self) -> None:
        """Shrubs, hedges and the tufts of the lawn, near where the camera paths go."""
        if 'flora' in self.omit:
            return
        flora = bridgeflora.Flora(self.seed, detail=self.detail)
        bridgeplanting.plant(flora, self.eyes, self.seed, self.lawn_colour)
        self.flora = flora
        self.children += flora.shapes()

    def _drive(self, car: Any, x_from: float, x_to: float, seconds: float, lane_z: float, y: float = 0.03) -> None:
        """``car`` along the street from ``x_from`` to ``x_to`` over ``seconds`` in the lane at ``lane_z``, on routes, nose along its way."""
        yaw = -math.pi / 2 if x_to > x_from else math.pi / 2
        self._daylight(car)
        car.rotation = _yaw(yaw)
        car.translation = (x_from, y, lane_z)
        clock = basenodes.TimeSensor(cycleInterval=seconds, loop=True)
        mover = basenodes.PositionInterpolator(key=[0.0, 1.0], keyValue=[(x_from, y, lane_z), (x_to, y, lane_z)])
        self._pool(car)
        self.routes += [(clock, 'fraction_changed', mover, 'set_fraction'), (mover, 'value_changed', car, 'set_translation')]
        self.children += [car, clock, mover]
        self.moving.append(car)

    @staticmethod
    def _pool(node: Any) -> None:
        """Mark the static meshes under ``node`` as unique, which the Vulkan pass keeps in its pooled store: a shape of a moving asset is held there too, and placed by writing its column."""
        for child in getattr(node, 'children', ()) or ():
            mesh = getattr(child, 'geometry', None)
            if mesh is not None and hasattr(mesh, 'static') and mesh.static:
                mesh.unique = True
            Bridge._pool(child)

    def light_counts(self, threshold: float = LIGHT_THRESHOLD) -> dict[str, int]:
        """How many lights the scene has: its light nodes, the assets' included, and its shapes whose emissive radiance reaches ``threshold`` (which ``emissiveLights`` would make lamps of)."""
        nodes = [node for node in self.children if isinstance(node, (basenodes.PointLight, basenodes.SpotLight, basenodes.DirectionalLight))]
        for node in self.children:
            nodes += list(getattr(node, 'lights', ()))
        glowing = 0
        for node in self.children:
            material = getattr(getattr(node, 'appearance', None), 'material', None) if isinstance(node, basenodes.Shape) else None
            if material is not None and hasattr(material, 'emissiveStrength') and float(max(material.emissiveColor)) * float(material.emissiveStrength) >= threshold:
                glowing += 1
        return {'nodes': len(nodes), 'emissive shapes': glowing}

    # -- the keys ----------------------------------------------------------------------
    WETNESS: ClassVar[tuple[tuple[str, float, float], ...]] = (('dry', 0.0, 0.0), ('damp', 0.35, 0.08), ('wet', 0.9, 0.4))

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
        if key == 'w':
            names = [name for name, _, _ in self.WETNESS]
            now = min(range(len(self.WETNESS)), key=lambda i: abs(self.WETNESS[i][1] - self.weather.wetness))
            name, wetness, puddles = self.WETNESS[(now + 1) % len(self.WETNESS)]
            self.weather.wetness, self.weather.puddles = wetness, puddles
            return 'surfaces %s (%s)' % (name, ', '.join(names))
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
