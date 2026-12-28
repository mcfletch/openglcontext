"""What a frame of a layer or a feature costs on GL and on WebGPU.

    python tests/helpers/_layer_frame_harness.py API SCENE [FRAMES]

``API`` is ``gl`` or ``webgpu`` and ``SCENE`` a key of :data:`SCENES`. The scene is drawn at ``BENCH_SIZE``
(``1280x720`` unless the environment says another) for 20 frames of warm-up and ``FRAMES`` (80) timed
ones, each ended by ``glFinish`` on GL and by the queue's ``on_submitted_work_done_sync`` on WebGPU.
``BENCH_MOVE=1`` moves the camera a little each frame, which is the case in which nothing a frame worked out
last time can be reused. One JSON line comes out::

    {"api": "gl", "scene": "terrain", "median": ..., "min": ..., "cpu": ..., "thread": ..., "wait": ..., "frames": 80}

``median`` and ``min`` are the frame in milliseconds, ``cpu`` the median time of ``OnDraw`` alone, ``thread`` the
median CPU time the thread spent in it (which a busy machine does not stretch, as it does ``cpu``) and ``wait``
the median frame less the median ``cpu``: what the GPU still had to do when the draw returned.

Run each cell in a process of its own, GL and WebGPU in turn, and compare the two within a pair: the GPU's clock
differs from one process to the next. The scenes are the layers of ``webgpu_layer_scenes.py`` at the sizes a game
draws them (60,000 grass cards, 3,000 trees, 20,000 particles, 200,000 splats, a 128 voxel volume, 42 widgets), and
a glTF model, water, a mirror, glass and a mix of terrain with vegetation.
"""
import json
import os
import statistics
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

import numpy as np

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.testing.scenes import scene_context
from tests.helpers import webgpu_layer_scenes as layers

WARMUP = 20
FRAMES = 80
SHADOWED = ('terrain_shadows', 'trees_shadows', 'mirror', 'forest', 'spheres_shadows')
#: Definition fields a scene is drawn with.
DEFINITIONS = {'glass': {'transmission': 'full'}}
#: The context class a scene draws in, where it is not the default's.
BASES: dict = {}


def size():
    return tuple(int(value) for value in os.environ.get('BENCH_SIZE', '1280x720').split('x'))


def sun(shadows=False, direction=(-0.6, -1, -0.3)):
    return basenodes.DirectionalLight(direction=direction, intensity=1.0, shadows=shadows)


def ground_view():
    return basenodes.Viewpoint(position=(0, 3.0, 40), orientation=(1, 0, 0, -0.15), fieldOfView=0.9)


def hills(layer_count=4, shadows=False):
    """A 257 by 257 height field of 300 m with ``layer_count`` splatted material layers."""
    from OpenGLContext.scenegraph.terrain.heightfield import HeightField
    from OpenGLContext.scenegraph.terrain.splat import SplatTerrain

    axis = np.linspace(0, 1, 257)
    x, z = np.meshgrid(axis, axis)
    grid = np.clip(0.5 + 0.3 * np.sin(x * 9) * np.cos(z * 7) + 0.1 * np.sin(x * 40 + z * 30), 0, 1)
    files = layers.material_files()
    terrain = SplatTerrain(HeightField(grid, 300.0, 40.0), ['grass', 'rock', 'dirt', 'sand'][:layer_count],
                           layers.control(layer_count, 128), material_fn=lambda name, _resolution: files[name])
    return [basenodes.Viewpoint(position=(0, 60, 120), orientation=(1, 0, 0, -0.5), fieldOfView=0.9),
            sun(shadows, (-0.5, -1, -0.4)), basenodes.Shape(geometry=terrain)]


def grass_cards(count=60000):
    from OpenGLContext.scenegraph.vegetation.billboards import InstancedBillboards

    positions, yaws, scales = layers.scatter(count, spread=60.0, seed=1)
    return basenodes.Shape(geometry=InstancedBillboards(positions, yaws, scales, layers.leaf_texture(), far_fade=70.0))


def grass_clumps(count=20000):
    from OpenGLContext.scenegraph.vegetation.clumps import InstancedClumps

    points, normals, uvs, indices = layers.clump_mesh()
    node = InstancedClumps(points, normals, uvs, indices, layers.leaf_texture())
    node.update_instances(*layers.scatter(count, spread=60.0, seed=2))
    return basenodes.Shape(geometry=node)


def tree_meshes(count=3000):
    shape = layers.trees(count=count)
    positions, yaws, scales = layers.scatter(count, spread=70.0, seed=4, height=(1.0, 1.6))
    node = shape.geometry
    node.all_pos, node.all_yaw, node.all_scale = positions, yaws, scales
    node.all_sp = np.zeros(count, int)
    node.update(0.0, 0.0, radius=60.0)
    return shape


def vegetation(kind, shadows=False):
    made = {'cards': grass_cards, 'clumps': grass_clumps, 'trees': tree_meshes}[kind]()
    return [ground_view(), sun(shadows), layers.floor(size=400.0), made]


def forest(shadows=True):
    """Terrain under 3,000 trees, 20,000 clumps and 60,000 grass cards, one sun with shadows."""
    from OpenGLContext.scenegraph.terrain.heightfield import HeightField
    from OpenGLContext.scenegraph.terrain.splat import SplatTerrain

    axis = np.linspace(0, 1, 129)
    x, z = np.meshgrid(axis, axis)
    grid = np.clip(0.4 + 0.1 * np.sin(x * 9) * np.cos(z * 7), 0, 1)
    files = layers.material_files()
    terrain = SplatTerrain(HeightField(grid, 300.0, 10.0), ['grass', 'rock', 'dirt', 'sand'], layers.control(4, 64),
                           material_fn=lambda name, _resolution: files[name])
    return [ground_view(), sun(shadows), basenodes.Shape(geometry=terrain), grass_cards(), grass_clumps(), tree_meshes()]


def particles(blending, shape='sprite', count=20000):
    """``count`` particles of one shape in three bursts, frozen where they are."""
    line = shape == 'line'
    node = layers.emitter(burst=count, maxParticles=count, blending=blending, size=1.2 if line else 0.5,
                          endSize=1.2 if line else 0.5, shape=shape, speed=0.5 if line else 0.0)
    node.burst_at((0, 0, 0), count=count)
    return [basenodes.Viewpoint(position=(0, 0.5, 14), fieldOfView=0.9), node]


def overlay():
    """The world behind the overlay of the HUD and a panel of 14 rows of a label, a toggle and a slider."""
    from OpenGLContext.ui.layout import Column
    from OpenGLContext.ui.panel import Panel
    from OpenGLContext.ui.widgets import Label, Slider, Toggle

    def panel():
        rows = []
        for row in range(14):
            rows += [Label(text='Setting number %d of the overlay panel' % row), Toggle(text='Option %d' % row, value=row % 2 == 0),
                     Slider(value=row / 14.0)]
        return Panel(children=[Column(children=rows)])

    BASES['overlay'] = layers.hud_context(layers.hud_readouts, panel)
    return layers.world_behind_the_overlay()


def splats(count):
    return [basenodes.Viewpoint(position=(0, 0.5, 9), fieldOfView=0.9), layers.splat_cloud(count=count, spread=3.0, harmonics=layers.view_dependent)]


def volume(style):
    """A ball of 128 voxels a side drawn in one of five styles."""
    from tests.helpers import webgpu_volume_scenes as volumes

    ball = volumes.ball
    volumes.ball = lambda _size=24, radius=0.38: ball(128, radius)
    try:
        return {'default': volumes.default_style, 'tone': volumes.tone_mapped, 'shaded': volumes.shaded,
                'isosurface': volumes.an_isosurface, 'maximum': volumes.a_maximum_projection}[style]()
    finally:
        volumes.ball = ball


def gallery():
    """The 12 MB glTF gallery of busts in ``tests/gallery``."""
    from OpenGLContext.loaders import gltf

    with open(os.path.join(os.path.dirname(os.path.dirname(HERE)), 'tests', 'gallery', 'gallery.glb'), 'rb') as source:
        loaded = gltf.load_gltf(source.read())
    return [basenodes.Viewpoint(position=(0, 1.6, 8), fieldOfView=0.9), basenodes.DirectionalLight(direction=(-0.5, -1, -0.4), intensity=1.0), loaded.group]


def standing_spheres(children, count=150):
    """``children`` and ``count`` spheres of one radius and colours of their own, in rows in front of the camera."""
    side = int(count ** 0.5) + 1
    for index in range(count):
        colour = ((index % 7) / 7.0, (index % 5) / 5.0, (index % 3) / 3.0)
        appearance = basenodes.Appearance(material=basenodes.Material(diffuseColor=colour))
        children.append(basenodes.Transform(
            translation=((index % side) * 1.3 - side * 0.65, 0.5, 25 - (index // side) * 1.3),
            children=[basenodes.Shape(appearance=appearance, geometry=basenodes.Sphere(radius=0.4))]))
    return children


def spheres_with_sun(shadows=True):
    """150 spheres on a floor under a sun, which casts shadows where ``shadows`` is true."""
    return standing_spheres([basenodes.Viewpoint(position=(0, 3.0, 40), orientation=(1, 0, 0, -0.15), fieldOfView=0.9),
                             sun(shadows), layers.floor(size=400.0)])


def water_scene():
    from tests.helpers import webgpu_water_scenes as water

    return water.a_lake_to_the_horizon()


def river_scene():
    from tests.helpers import webgpu_water_scenes as water

    return water.a_river()


def mirror_scene():
    from tests.helpers import webgpu_mirror_scenes as mirrors

    return mirrors.a_mirror_on_the_wall()


def glass_scene():
    from tests.helpers import scenes

    return scenes.clear_glass()


SCENES = {
    'terrain': lambda: hills(),
    'terrain_shadows': lambda: hills(shadows=True),
    'cards': lambda: vegetation('cards'),
    'clumps': lambda: vegetation('clumps'),
    'trees': lambda: vegetation('trees'),
    'trees_shadows': lambda: vegetation('trees', shadows=True),
    'forest': lambda: forest(),
    'forest_unshadowed': lambda: forest(shadows=False),
    'sprites': lambda: particles('additive'),
    'points': lambda: particles('additive', 'point'),
    'lines': lambda: particles('alpha', 'line'),
    'quads': lambda: particles('alpha', 'quad'),
    'overlay': overlay,
    'splats_30000': lambda: splats(30000),
    'splats_200000': lambda: splats(200000),
    'volume': lambda: volume('default'),
    'volume_tone_mapped': lambda: volume('tone'),
    'volume_shaded': lambda: volume('shaded'),
    'volume_isosurface': lambda: volume('isosurface'),
    'volume_maximum': lambda: volume('maximum'),
    'water': water_scene,
    'river': river_scene,
    'mirror': mirror_scene,
    'glass': glass_scene,
    'gallery': gallery,
    'spheres': lambda: spheres_with_sun(False),
    'spheres_shadows': spheres_with_sun,
    'water_and_spheres': lambda: standing_spheres(water_scene()),
    'mirror_and_spheres': lambda: standing_spheres(mirror_scene()),
}


def scene_for(name):
    """The nodes of scene ``name`` and the keyword arguments :func:`~OpenGLContext.testing.scenes.scene_context` takes for it."""
    children = SCENES[name]()
    return children, {'base': BASES.get(name), 'shadows': name in SHADOWED, 'environment': {'OPENGLCONTEXT_IBL': 'off'},
                      **DEFINITIONS.get(name, {})}


def synchroniser(api, context):
    """A call that returns once the GPU has finished what it was given."""
    if api == 'webgpu':
        return context.windowsystem.device.wgpu.queue.on_submitted_work_done_sync
    from OpenGL.GL import glFinish

    return glFinish


def moved(context):
    """A function that places the context's camera for frame ``index``, 0.3 m in a circle about where it starts.

    One frame is drawn first: it binds the scene's viewpoint, which is where the camera starts.
    """
    context.OnDraw(force=1)
    platform = context.platform
    home = tuple(float(each) for each in platform.position[:3])

    def place(index):
        platform.setPosition((home[0] + 0.3 * np.sin(index * 0.2), home[1], home[2] + 0.3 * np.cos(index * 0.2)))

    return place


def measure(api, name, frames=FRAMES, move=False):
    """The times of ``frames`` frames of scene ``name``: ``{'median', 'min', 'cpu', 'wait'}`` in milliseconds."""
    children, options = scene_for(name)
    totals, drawn, threaded = [], [], []
    with scene_context(children, size=size(), api=api, **options) as context:
        place = moved(context) if move else None
        finish = synchroniser(api, context)
        for index in range(frames + WARMUP):
            if place is not None:
                place(index)
            started, busy = time.perf_counter(), time.thread_time()
            context.OnDraw(force=1)
            returned, busy = time.perf_counter(), time.thread_time() - busy
            finish()
            ended = time.perf_counter()
            if index >= WARMUP:
                drawn.append((returned - started) * 1000.0)
                threaded.append(busy * 1000.0)
                totals.append((ended - started) * 1000.0)
    median, cpu = statistics.median(totals), statistics.median(drawn)
    return {'median': round(median, 3), 'min': round(min(totals), 3), 'cpu': round(cpu, 3), 'thread': round(statistics.median(threaded), 3),
            'wait': round(median - cpu, 3)}


def main():
    api, name = sys.argv[1], sys.argv[2]
    frames = int(sys.argv[3]) if len(sys.argv) > 3 else FRAMES
    os.environ.setdefault('OPENGLCONTEXT_BACKEND', 'egl')
    found = measure(api, name, frames, move=bool(os.environ.get('BENCH_MOVE')))
    print(json.dumps({'api': api, 'scene': name, **found, 'frames': frames}), flush=True)


if __name__ == '__main__':
    main()
