"""What a population of animated people costs a frame in a lamp-lit street, on GL and on Vulkan.

    python tests/helpers/_crowd_street_harness.py API FIGURES [FRAMES] [lamps=60] [shadow_lamps=2] [size=1280x720]
                                                  [figures=roster|synthetic] [slice=1] [ladder=0] [walkers=0.6] [length=120] [profile=FILE] [capture=FILE.npy]
                                                  [levels=DIR] [level_distance=15] [without=FOG,BLOOM,...] [detail=1]

``API`` is ``gl`` or ``vulkan``.  The street is ``length`` metres of lane between two rows of houses, with a lamp every
``length / lamps`` metres on alternate sides, a moon with shadows, and ``shadow_lamps`` lamps near the camera that cast
shadows as well.  ``FIGURES`` people stand talking or walk the lane (``walkers`` is the share that walk) in a
:class:`~OpenGLContext.character.population.Population`, drawn from the twelve builds of the showcase's roster where they are
generated (``figures=roster``) and from a synthetic rig of 57 joints and 4096 vertices where they are not.  The roster is the
``.glb`` files in ``<application data>/OpenGLContext/showcase/figures``, which the showcase writes; a machine without that folder
draws the synthetic rig, and ``figures=synthetic`` asks for it.  A walker's stride is measured from its walk clip on a humanoid
skeleton, which the synthetic rig does not have, so its walkers take ``FIXED_STRIDE``.  The report's ``provenance`` says which
figures were drawn and whether strides were measured.  The camera is at eye height at one end of the street, looking along it.

``slice=1`` turns on the settings of the hero town's slice view (volumetric fog, weather, bloom, temporal upscaling from half
the size, screen-space reflections, the quality ladder), which a GL context takes the ones it has of.  ``ladder=1`` leaves the quality ladder running, at the target ``OPENGLCONTEXT_QUALITY_TARGET_MS`` names (15 ms by default), where the
slice holds it still.  ``without`` names settings of
that list to leave out, by the part of the variable's name after ``OPENGLCONTEXT_`` (``without=BLOOM,REFLECTIONS``), so the cost of each
shows as the difference between two runs.  A frame is
``Population.update`` (walkers, clips, skeletons, palettes) and ``Context.OnDraw``; ``FRAMES`` of them are timed after the
warm-up, in blocks that end on a wait for the GPU, so a block's time per frame is what the pair sustains.  The report is one
JSON object: the median milliseconds of the update, of the draw's CPU time and of the sustained frame, and the milliseconds
each stage of the draw took in the main thread. ``capture`` saves the last frame as a NumPy array, which is how two
builds of the engine are compared by what they draw.

The context is made by :func:`~OpenGLContext.testing.scenes.scene_context`, so a run is windowless where
``OPENGLCONTEXT_TEST_WINDOWING=offscreen``, and under ``OPENGLCONTEXT_BACKEND=egl`` GL is made through EGL.
"""
from __future__ import annotations

import cProfile
import importlib
import json
import math
import os
import sys
import time
from typing import Any, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, os.path.dirname(HERE))

import numpy as np

#: The settings of the hero town's slice view that are not the API and the window.
SLICE = {
    'OPENGLCONTEXT_VOLUMETRIC_FOG': '1', 'OPENGLCONTEXT_WEATHER': '1', 'OPENGLCONTEXT_BLOOM': '1', 'OPENGLCONTEXT_AO': 'rays',
    'OPENGLCONTEXT_TAA': 'taau', 'OPENGLCONTEXT_RENDER_SCALE': '0.5', 'OPENGLCONTEXT_REFLECTIONS': 'screen',
    # The slice view runs the quality ladder, which moves the render scale to hold a frame time; a measurement holds it still.
    'OPENGLCONTEXT_QUALITY_ADAPT': 'off',
}
#: The ground speed in metres a second a walking clip is taken to carry a figure at where the figure has no humanoid skeleton to measure it on.
FIXED_STRIDE = 1.3
WARMUP = 40
BLOCK = 10
#: The passes of a frame whose main-thread time is reported, by API.
STAGES = {
    'gl': ('OpenGLContext.passes._flat:FlatPass.renderFrameShadows', 'OpenGLContext.passes._flat:FlatPass.gatherPaths',
           'OpenGLContext.passes._flat:FlatPass.setupViewLighting', 'OpenGLContext.passes._flat:FlatPass.shaderRenderOpaque',
           'OpenGLContext.passes._flat:FlatPass.shaderRenderTransparent'),
    'vulkan': ('OpenGLContext.passes.device.devicepass:DevicePass.draw_frame', 'OpenGLContext.passes.device.devicepass:DevicePass.prepare',
               'OpenGLContext.passes.device.shapestage:DeviceShapes.shape_draws', 'OpenGLContext.passes.device.nodestage:DeviceNodes.node_draws',
               'OpenGLContext.passes.device.shadowstage:DeviceShadows.plan_shadows', 'OpenGLContext.passes.device.devicepass:DevicePass.encode_lit_gbuffer',
               'OpenGLContext.passes.device.screenstage:DeviceScreen.encode_screen_space'),
}


def _options(argv: list[str]) -> dict[str, str]:
    options = {'lamps': '60', 'shadow_lamps': '2', 'size': '1280x720', 'figures': 'roster', 'slice': '1', 'walkers': '0.6', 'length': '120',
               'seed': '5', 'lod': '1', 'builds': '12', 'level_distance': '15'}
    for item in argv:
        if '=' in item:
            key, value = item.split('=', 1)
            options[key] = value
    return options


def street(options: dict[str, str]) -> list[Any]:
    """The street's nodes: ground, two rows of houses, the lamps, the moon and the viewpoint."""
    from OpenGLContext.scenegraph.basenodes import (
        Appearance, Box, DirectionalLight, NavigationInfo, PhysicalMaterial, PointLight, Shape, Transform, Viewpoint)
    length = float(options['length'])
    lamps = int(options['lamps'])
    stone = Appearance(material=PhysicalMaterial(baseColor=(0.32, 0.29, 0.26), metallic=0.0, roughness=0.55))
    plaster = Appearance(material=PhysicalMaterial(baseColor=(0.62, 0.55, 0.42), metallic=0.0, roughness=0.8))
    timber = Appearance(material=PhysicalMaterial(baseColor=(0.25, 0.16, 0.09), metallic=0.0, roughness=0.7))
    iron = Appearance(material=PhysicalMaterial(baseColor=(0.1, 0.1, 0.11), metallic=0.9, roughness=0.4))

    def block(appearance: Any, size: tuple[float, float, float], at: tuple[float, float, float]) -> Any:
        return Transform(translation=at, children=[Shape(appearance=appearance, geometry=Box(size=size))])

    children: list[Any] = [Viewpoint(position=(0.0, 1.7, 6.0), orientation=(1, 0, 0, -0.03)), NavigationInfo(headlight=False),
                           block(stone, (36.0, 0.2, length + 30.0), (0.0, -0.1, 6.0 - (length + 30.0) / 2.0))]
    rng = np.random.default_rng(int(options['seed']))
    z = 4.0
    while z > -length:
        depth = float(rng.uniform(7.0, 11.0))
        for side in (-1.0, 1.0):
            height = float(rng.uniform(5.0, 11.0))
            children.append(block(plaster, (9.0, height, depth), (side * 14.5, height / 2.0, z - depth / 2.0)))
            children.append(block(timber, (0.4, 0.5, depth), (side * 9.8, 3.5, z - depth / 2.0)))
        z -= depth + 0.4
    children.append(DirectionalLight(direction=(-0.35, -1.0, -0.45), color=(0.55, 0.65, 1.0), intensity=0.5, shadows=True))
    shadow_lamps = int(options['shadow_lamps'])
    for number in range(lamps):
        z = 2.0 - (number + 0.5) * length / max(lamps, 1)
        x = 7.5 if number % 2 else -7.5
        children.append(block(iron, (0.15, 3.6, 0.15), (x, 1.8, z)))
        children.append(PointLight(location=(x, 3.7, z), color=(1.0, 0.62, 0.28), intensity=10.0, radius=16.0, shadows=number < shadow_lamps))
    return children


def roster_documents(options: dict[str, str]) -> tuple[list[tuple[Any, Any]], str]:
    """Each build's parsed glTF and the parsed glTF of its coarser level (None for no level), and where the builds came from.

    The builds are the showcase roster's files where they are generated (``'roster'``), else a synthetic rig (``'synthetic'``).
    ``levels=DIR`` names the folder of the coarser files, which are named as the roster's are."""
    from OpenGLContext.loaders.gltf import parse_gltf
    wanted = int(options['builds'])
    if options['figures'] == 'roster':
        from OpenGLContext import userpaths
        folder = os.path.join(userpaths.appdatadirectory(), 'OpenGLContext', 'showcase', 'figures')
        names = sorted(name for name in os.listdir(folder) if name.endswith('.glb')) if os.path.isdir(folder) else []
        if names:
            coarse = options.get('levels', '')
            return [(parse_gltf(os.path.join(folder, name)),
                     parse_gltf(os.path.join(coarse, name)) if coarse and os.path.exists(os.path.join(coarse, name)) else None)
                    for name in names[:wanted]], 'roster'
    from helpers._crowd_asset import crowd_character_glb
    return [(parse_gltf(crowd_character_glb(joints=57, vertices=4096, seed=11 + n)), None) for n in range(min(wanted, 3))], 'synthetic'


def walk_stride(model: Any, walk: str) -> tuple[float, str]:
    """The ground speed ``walk`` carries ``model`` at, and ``'measured'`` or ``'fixed'`` for how it was found.

    A model with no humanoid hips and feet to sample is given ``FIXED_STRIDE``."""
    from OpenGLContext.character import gaitmeasure
    humanoid = model.humanoid
    if humanoid is None or 'hips' not in humanoid or not all(bone in humanoid for _side, bone in gaitmeasure.FEET):
        return FIXED_STRIDE, 'fixed'
    return gaitmeasure.measure_stride(model, walk), 'measured'


def people(count: int, options: dict[str, str]) -> tuple[Any, list[Any], dict[str, str]]:
    """A :class:`~OpenGLContext.character.population.Population` of ``count`` people on the street, the nodes that place them
    and their provenance: ``figures`` is ``'roster'`` or ``'synthetic'`` and ``stride`` is ``'measured'``, ``'fixed'`` or ``'none'`` (no walkers)."""
    from OpenGLContext.character import levels
    from OpenGLContext.character.animationlod import AnimationLOD
    from OpenGLContext.character.model import CharacterModel
    from OpenGLContext.character.population import Population
    from OpenGLContext.character.routes import Route
    from OpenGLContext.loaders.gltf import load_gltf
    from OpenGLContext.scenegraph.basenodes import Transform
    length = float(options['length'])
    rng = np.random.default_rng(int(options['seed']) + 1)
    routes = [Route([(-3.0, 0.0), (-3.0, -length)], ends='wrap', name='west'), Route([(3.0, 0.0), (3.0, -length)], ends='wrap', name='east')]
    population = Population(routes=routes, lod=AnimationLOD() if options['lod'] == '1' else None, ground=None, elevation=0.0)
    documents, source = roster_documents(options)
    strides: dict[int, float] = {}
    how: set[str] = set()
    nodes = []
    for number in range(count):
        build = number % len(documents)
        model = CharacterModel(load_gltf(document=documents[build][0]))
        if documents[build][1] is not None:
            levels.add_level(model, load_gltf(document=documents[build][1]), float(options['level_distance']))
        names = sorted(model.clips)
        idle = 'Idle_Loop' if 'Idle_Loop' in model.clips else names[0]
        walk = 'Walk_Loop' if 'Walk_Loop' in model.clips else names[-1]
        x, z = float(rng.uniform(-8.0, 8.0)), float(rng.uniform(-length, 0.0))
        node = Transform(translation=(x, 0.0, z), rotation=(0.0, 1.0, 0.0, float(rng.uniform(0.0, 6.28))),
                         children=[Transform(rotation=(0.0, 1.0, 0.0, math.pi), children=[model.group])])
        nodes.append(node)
        offset, rate = float(rng.uniform(0.0, 2.0)), float(rng.uniform(0.92, 1.08))
        if rng.uniform() < float(options['walkers']):
            if build not in strides:
                strides[build], found = walk_stride(model, walk)
                how.add(found)
            west = x < 0.0
            heading = math.pi if west else 0.0
            population.add_walker(model, node, 0 if west else 1, walk=walk, idle=idle, stride=strides[build], pace=float(rng.uniform(1.1, 1.5)),
                                  lane=float(rng.uniform(-0.8, 0.8)), offset=offset, rate=rate, near=(x, z), heading=heading)
        else:
            population.add_idle(model, node, idle, offset=offset, rate=rate)
    stride = 'none' if not how else how.pop() if len(how) == 1 else 'mixed'
    return population, nodes, {'figures': source, 'stride': stride}


def _synchroniser(api: str, context: Any) -> Any:
    """A call that returns once the GPU has finished what it was given."""
    if api == 'vulkan':
        return context.windowsystem.device.wait_idle
    from OpenGL.GL import glFinish
    return glFinish


def _device_name(api: str, context: Any) -> str:
    """The device the frames were drawn on, as the driver names it."""
    if api == 'vulkan':
        return str(context.windowsystem.device.description)
    from OpenGL.GL import GL_RENDERER, glGetString
    return glGetString(GL_RENDERER).decode()


#: The steps inside the GL shadow stage, which ``detail=1`` also reports.  They overlap: each includes the ones under it.
SHADOW_DETAIL = tuple('OpenGLContext.passes.' + name for name in (
    'glshadows:Shadows.render', 'glshadows:Shadows._renderDirectional', 'glshadows:Shadows._renderPoint',
    'glshadows:Shadows._renderCubeFaces', 'shadowplan:ShadowPlanner.castersInReach', 'shadowplan:ShadowPlanner.cullOccluders',
    'glshadows:Shadows._renderDepth', 'glshadows:Shadows._depthGrouping', 'glshadows:Shadows._renderDepthGroups',
    'glshadows:Shadows._placeDepthGroup', 'shadowplan:ShadowPlanner.castersWithin', 'shadowplan:ShadowPlanner.casterBoxes',
    'shadowplan:ShadowPlanner.visibleCasters', 'shadowplan:ShadowPlanner.refresh', 'shadowplan:ShadowPlanner.cascadeCasters'))


def _stage_timers(api: str, detail: bool = False) -> dict[str, list[float]]:
    """Wrap the draw's stages so each adds the main-thread seconds it took to ``totals``; the totals by stage name."""
    totals: dict[str, list[float]] = {}
    for spec in STAGES[api] + (SHADOW_DETAIL if detail and api == 'gl' else ()):
        module, rest = spec.split(':')
        owner_name, method = rest.split('.')
        owner = getattr(importlib.import_module(module), owner_name)
        inner = getattr(owner, method)
        key = method
        totals[key] = [0.0]

        def wrapper(*args: Any, __inner: Any = inner, __key: str = key, **named: Any) -> Any:
            started = time.perf_counter()
            try:
                return __inner(*args, **named)
            finally:
                totals[__key][0] += time.perf_counter() - started
        setattr(owner, method, wrapper)
    return totals


class GpuClock:
    """The milliseconds the GPU took over each frame, read a few frames late without waiting.

    On GL the frame is the update's dispatches and the draw, between two ``GL_TIME_ELAPSED`` queries; on Vulkan it is the
    commands of the frame (the update's dispatches are a submission of their own and are not in it), between the two
    timestamps the quality ladder's timer takes.
    """

    RING = 8

    def __init__(self, api: str, context: Any) -> None:
        self.api = api
        self.samples: list[float] = []
        self._turn = 0
        if api == 'vulkan':
            from OpenGLContext.passes.device import qualitypacer
            device = context.windowsystem.device
            self._timer = device.create_timer()
            clock = self
            started, stopped = qualitypacer.QualityPacer.start, qualitypacer.QualityPacer.stop

            def start(pacer: Any, frame: Any) -> None:
                started(pacer, frame)
                if clock._timer is not None and clock._timer.idle:
                    frame.stamp(clock._timer, 0)
                    clock._open = True

            def stop(pacer: Any, frame: Any, scale: float) -> None:
                stopped(pacer, frame, scale)
                if getattr(clock, '_open', False):
                    clock._open = False
                    frame.stamp(clock._timer, 1)
                    frame.resolve(clock._timer, None)

            qualitypacer.QualityPacer.start, qualitypacer.QualityPacer.stop = start, stop
            self._read = 0
        else:
            from OpenGL import GL
            self._gl = GL
            self._queries = [int(v) for v in GL.glGenQueries(self.RING)]
            self._pending: list[Optional[Any]] = [None] * self.RING

    def begin(self) -> None:
        if self.api == 'vulkan':
            return
        GL = self._gl
        slot = self._turn % self.RING
        self._collect(slot)
        GL.glBeginQuery(GL.GL_TIME_ELAPSED, self._queries[slot])
        self._pending[slot] = True

    def end(self) -> None:
        if self.api == 'vulkan':
            timer = self._timer
            if timer is not None:
                timer.poll()
                if timer.reading != self._read and timer.milliseconds is not None:
                    self._read = timer.reading
                    self.samples.append(float(timer.milliseconds))
            return
        self._gl.glEndQuery(self._gl.GL_TIME_ELAPSED)
        self._turn += 1

    def _collect(self, slot: int) -> None:
        if self._pending[slot]:
            GL = self._gl
            self.samples.append(float(GL.glGetQueryObjectuiv(self._queries[slot], GL.GL_QUERY_RESULT)) / 1e6)
            self._pending[slot] = None


def _median(samples: list[float]) -> float:
    return round(float(np.median(samples)), 3)


def slice_environment(options: dict[str, str]) -> dict[str, str]:
    """The environment ``slice=1`` draws with, less the settings ``without`` names; none for ``slice=0``.

    ``ladder=1`` leaves the quality ladder running, at the target ``OPENGLCONTEXT_QUALITY_TARGET_MS`` sets, where the measurement
    otherwise holds it still.
    """
    if options['slice'] != '1':
        return {}
    environment = dict(SLICE)
    if options.get('ladder') == '1':
        environment['OPENGLCONTEXT_QUALITY_ADAPT'] = 'settings'
    for name in filter(None, options.get('without', '').split(',')):
        environment.pop('OPENGLCONTEXT_' + name, None)
    return environment


def measure(api: str, figures: int, frames: int, options: dict[str, str]) -> dict[str, Any]:
    """Time ``frames`` frames of the street with ``figures`` people on ``api``; the report."""
    from OpenGLContext.character.animationlod import ViewCone
    from OpenGLContext.scenegraph.basenodes import Transform
    from OpenGLContext.testing.scenes import scene_context
    width, height = (int(v) for v in options['size'].split('x'))
    environment = slice_environment(options)
    population, nodes, provenance = people(figures, options)
    children = street(options) + nodes
    totals = _stage_timers(api, options.get('detail') == '1')
    update, draw, sustained = [], [], []
    profiler = cProfile.Profile() if options.get('profile') else None
    stages: dict[str, list[float]] = {key: [] for key in totals}
    with scene_context(children, size=(width, height), api=api, environment=environment) as context:
        wait = _synchroniser(api, context)
        clock = GpuClock(api, context)
        started = None
        for frame in range(frames + WARMUP):
            platform = context.getViewPlatform()
            eye = tuple(float(v) for v in platform.position[:3])
            view = ViewCone.from_platform(platform)
            before = {key: value[0] for key, value in totals.items()}
            if frame == WARMUP:
                wait()
                started = time.perf_counter()
            if frame == WARMUP and profiler is not None:
                profiler.enable()
            if frame == WARMUP:
                clock.samples.clear()
            clock.begin()
            a = time.perf_counter()
            population.update(1.0 / 60.0, eye, view, mode=context)
            b = time.perf_counter()
            context.OnDraw(force=1)
            c = time.perf_counter()
            clock.end()
            if frame >= WARMUP:
                update.append((b - a) * 1000.0)
                draw.append((c - b) * 1000.0)
                for key, value in totals.items():
                    stages[key].append((value[0] - before[key]) * 1000.0)
                if (frame - WARMUP + 1) % BLOCK == 0:
                    wait()
                    now = time.perf_counter()
                    sustained.append((now - started) * 1000.0 / BLOCK)
                    started = now
        if profiler is not None:
            profiler.disable()
            profiler.dump_stats(options['profile'])
        if options.get('capture'):
            from OpenGLContext.testing.scenes import drawn_image
            np.save(options['capture'], drawn_image(context))
        stats = context.renderStats
        shapes, draws = stats.shapes, stats.draws
        gpu = _device_name(api, context)
    report = {'api': api, 'gpu': gpu, 'figures': figures, 'lamps': int(options['lamps']), 'size': options['size'], 'frames': frames,
              'gpu_ms': _median(clock.samples) if clock.samples else None, 'update_ms': _median(update), 'draw_cpu_ms': _median(draw), 'frame_ms': _median(sustained),
              'provenance': provenance, 'posed': int(population.posed), 'shapes': shapes, 'draws': draws,
              'stages_ms': {key: _median(values) for key, values in stages.items()}}
    return report


def main() -> None:
    api = sys.argv[1]
    figures = int(sys.argv[2])
    frames = int(sys.argv[3]) if len(sys.argv) > 3 and '=' not in sys.argv[3] else 60
    options = _options(sys.argv[3:])
    print(json.dumps(measure(api, figures, frames, options)), flush=True)


if __name__ == '__main__':
    main()
