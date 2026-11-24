"""What a crowd of skinned figures costs a frame on GL and on WebGPU, with the skeleton on the processor and on the GPU.

    python tests/helpers/_crowd_api_perf_harness.py API FIGURES [FRAMES] [skeleton=cpu|gpu] [joints=57] [vertices=4096]

``API`` is ``gl`` or ``webgpu``.  The figures are one rig of ``joints`` bones and ``vertices`` skinned vertices,
each on its own clip and clock, laid out on a grid and posed by one :class:`~OpenGLContext.character.crowd.Crowd`.
A frame is ``Crowd.update`` (clips, skeleton and palettes) and the draw, each timed to the end of the work the GPU
was given: ``glFinish`` on GL, a read of the last byte of a buffer on WebGPU.  Reports one JSON object with the
median milliseconds of each half.

The context is made by :func:`~OpenGLContext.testing.scenes.scene_context`, so a run is windowless where
``OPENGLCONTEXT_TEST_WINDOWING=offscreen``.
"""
import json
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, os.path.dirname(HERE))

import numpy as np

from OpenGLContext.character.crowd import Crowd
from OpenGLContext.character.model import CharacterModel
from OpenGLContext.loaders.gltf import load_gltf, parse_gltf
from OpenGLContext.scenegraph.basenodes import DirectionalLight, Transform
from OpenGLContext.testing.scenes import scene_context
from helpers._crowd_asset import crowd_character_glb

WARMUP = 14


def _options(argv):
    options = {'skeleton': 'gpu', 'joints': 57, 'vertices': 4096}
    for item in argv:
        if '=' in item:
            key, value = item.split('=', 1)
            options[key] = value if key == 'skeleton' else int(value)
    return options


def _children(figures, options):
    document = parse_gltf(crowd_character_glb(joints=options['joints'], vertices=options['vertices']))
    models, roots = [], []
    columns = int(math.ceil(math.sqrt(figures)))
    names = None
    for index in range(figures):
        model = CharacterModel(load_gltf(document=document))
        model.mixer.pose_write = 'exposed'
        names = names or sorted(model.clips)
        model.play(names[index % len(names)])
        model.mixer.layers[0].tracks[0].time = (index * 0.037) % 1.0
        gx, gz = (index % columns) - columns / 2.0, (index // columns) * 1.4
        roots.append(Transform(translation=(gx * 1.2, -1.0, -gz), children=[model.group]))
        models.append(model)
    roots.append(DirectionalLight(direction=(-0.3, -0.5, -1.0), color=(1, 1, 1), intensity=2.0))
    return models, roots


def _synchroniser(api, context):
    """A call that returns once the GPU has finished what it was given."""
    if api == 'webgpu':
        from OpenGLContext.render.device import BufferUsage
        device = context.windowsystem.device
        probe = device.create_buffer(BufferUsage.COPY_SRC, size=4)
        return lambda: device.wgpu.queue.read_buffer(probe.wgpu, 0, 4)
    from OpenGL.GL import glFinish
    return glFinish


def _median(samples):
    return round(float(np.median(samples)), 3)


def main():
    api = sys.argv[1]
    figures = int(sys.argv[2])
    frames = int(sys.argv[3]) if len(sys.argv) > 3 and '=' not in sys.argv[3] else 60
    options = _options(sys.argv[3:])
    models, roots = _children(figures, options)
    crowd = Crowd(compute=options['skeleton'] == 'gpu')
    for model in models:
        crowd.add(model)
    update, draw = [], []
    with scene_context(roots, size=(640, 360), api=api, ibl='off') as context:
        context.platform.setPosition((0, 2, 14))
        wait = _synchroniser(api, context)
        for frame in range(frames + WARMUP):
            started = time.perf_counter()
            crowd.update(1 / 60.0, mode=context)
            posed = time.perf_counter()
            context.OnDraw(force=1)
            wait()
            done = time.perf_counter()
            if frame >= WARMUP:
                update.append((posed - started) * 1000.0)
                draw.append((done - posed) * 1000.0)
        on_gpu = crowd._skeleton is not None  # noqa: SLF001 Crowd offers no public view of its compute skeleton
    print(json.dumps({'api': api, 'figures': figures, 'skeleton': options['skeleton'], 'on_gpu': on_gpu,
                      'update_ms': _median(update), 'draw_ms': _median(draw),
                      'frame_ms': round(_median(update) + _median(draw), 3), 'frames': frames}), flush=True)


if __name__ == '__main__':
    main()
