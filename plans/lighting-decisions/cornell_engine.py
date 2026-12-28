"""The box room (a red wall, a green wall, a white cube, one lamp) drawn by the engine in each lighting mode.

``cornell_engine.py OUT_DIR [--scene glow] [MODE ...]`` writes one 8-bit PNG per mode and ``scene.json``, the geometry and lamp the Blender
script ``cornell_reference.py`` builds the path-traced reference from. Everything is linear light with no tone
curve (``OPENGLCONTEXT_TONE_MAPPING=none``), so a pixel is the light the surface sends to the camera and the
engine's picture can be compared with the reference's.

Run from the repository root with the workspace virtualenv::

    PYTHONPATH=openglcontext .venv/bin/python openglcontext/plans/lighting-decisions/cornell_engine.py /tmp/cornell
    PYTHONPATH=openglcontext .venv/bin/python openglcontext/plans/lighting-decisions/cornell_engine.py /tmp/cornell --scene glow

The pictures go in ``OUT_DIR/cornell`` or ``OUT_DIR/glow``. In ``glow`` there is no lamp and the red wall emits.
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

from OpenGLContext import atomicfiles  # noqa: E402 the import path is set above
from OpenGLContext.passes import lightmapcapture  # noqa: E402 the import path is set above
from OpenGLContext.scenegraph import basenodes  # noqa: E402 the import path is set above
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 the import path is set above
from tests.helpers.lightmap_box import box_room  # noqa: E402 the import path is set above

SIZE = (640, 480)
#: Frames drawn before a picture is kept: the screen-space passes read the frame before.
SETTLE = 8
#: Linear scale applied to what the engine writes, so the lit surfaces sit well under 1.
EXPOSURE = '1.0'
LAMP = dict(intensity=3.0, attenuation=(0.0, 0.0, 1.0))
LINEAR = {'OPENGLCONTEXT_TONE_MAPPING': 'none', 'OPENGLCONTEXT_EXPOSURE': EXPOSURE}
NO_ENVIRONMENT = dict(LINEAR, OPENGLCONTEXT_IBL='off')
ENGINE_ENVIRONMENT = dict(LINEAR)

#: name -> (environment, bounces baked or None, probe grid bounces or None)
MODES = {
    'direct': (NO_ENVIRONMENT, None, None),
    'engine-default': (ENGINE_ENVIRONMENT, None, None),
    'engine-default+ao': (dict(ENGINE_ENVIRONMENT, OPENGLCONTEXT_AO='gtao'), None, None),
    'ssgi': (dict(NO_ENVIRONMENT, OPENGLCONTEXT_SSGI='1'), None, None),
    'engine-default+ssgi': (dict(ENGINE_ENVIRONMENT, OPENGLCONTEXT_SSGI='1'), None, None),
    'lightmap-1-bounce': (NO_ENVIRONMENT, 1, None),
    'lightmap-3-bounces': (NO_ENVIRONMENT, 3, None),
    'probe-grid': (ENGINE_ENVIRONMENT, None, 2),
}

#: The modes each scene is drawn in.
SCENE_MODES = {
    'cornell': ('direct', 'engine-default', 'engine-default+ao', 'ssgi', 'engine-default+ssgi', 'lightmap-1-bounce', 'lightmap-3-bounces'),
    'glow': ('direct', 'engine-default', 'engine-default+ao', 'ssgi', 'engine-default+ssgi', 'lightmap-1-bounce', 'lightmap-3-bounces'),
    'probes': ('direct', 'engine-default', 'probe-grid'),
}

#: Where the three moving objects of ``probes`` stand: x, y, z in metres, and their radius.
BALLS = ((-1.35, 0.4, 1.0), (0.0, 0.4, 1.6), (1.35, 0.4, 1.0))
BALL_RADIUS = 0.4


#: The glowing wall's emitted radiance, linear, and what it replaces the lamp with in the ``glow`` scene.
GLOW = (0.9, 0.06, 0.05)


def room(scene='cornell'):
    """``(children, receivers, lamp)``: ``scene`` is ``cornell`` (one lamp) or ``glow`` (no lamp, the red wall emits)."""
    children, receivers = box_room()
    lamp = next(node for node in children if isinstance(node, basenodes.PointLight))
    for name, value in LAMP.items():
        setattr(lamp, name, value)
    if scene == 'probes':
        from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
        for position in BALLS:
            material = PhysicalMaterial(baseColor=(0.8, 0.8, 0.8), metallic=0.0, roughness=1.0)
            children.append(basenodes.Transform(translation=position, children=[basenodes.Shape(
                geometry=basenodes.Sphere(radius=BALL_RADIUS), appearance=basenodes.Appearance(material=material))]))
    if scene == 'glow':
        lamp.on = False
        lamp.intensity = 0.0
        red = next(node for node in receivers if tuple(node.appearance.material.baseColor)[0] > 0.5 > tuple(node.appearance.material.baseColor)[1])
        red.appearance.material.emissiveColor = GLOW
    return children, receivers, lamp


def describe(children, lamp, scene='cornell'):
    """The geometry and the lamp as plain data for the reference renderer."""
    faces = []
    for node in children:
        if isinstance(node, basenodes.Shape):
            positions = np.asarray(node.geometry.positions, dtype=float)
            material = node.appearance.material
            faces.append({'corners': positions.tolist(), 'color': [float(c) for c in material.baseColor],
                          'emissive': [float(c) for c in material.emissiveColor]})
    viewpoint = next(node for node in children if isinstance(node, basenodes.Viewpoint))
    balls = [{'center': list(position), 'radius': BALL_RADIUS, 'color': [0.8, 0.8, 0.8]} for position in BALLS] if scene == 'probes' else []
    return {'scene': scene, 'balls': balls, 'faces': faces, 'lamp': {'location': [float(c) for c in lamp.location],
                                     'color': [float(c) for c in lamp.color], 'intensity': float(lamp.intensity)},
            'camera': {'position': [float(c) for c in viewpoint.position], 'fov_degrees': 45.0}, 'size': list(SIZE)}


def render(name, out, scene):
    environment, bounces, probes = MODES[name]
    children, receivers, lamp = room(scene)
    if probes is not None:
        from OpenGLContext.passes import probegridbake
        from OpenGLContext.scenegraph.lightprobegrid import LightProbeGrid
        grid = LightProbeGrid(center=(0.0, 2.0, 0.0), size=(3.2, 3.2, 3.2), resolution=(5, 5, 5))
        # The bake moves the camera to each probe, so it is made in a context of its own.
        with scene_context(room(scene)[0] + [grid], size=(64, 64), environment=environment) as baking:
            probegridbake.bake_probe_grid(baking, grid, size=24, bounces=probes, frames_before=0)
        children.append(grid)
    with scene_context(children, size=SIZE, environment=environment) as context:
        if bounces is not None:
            for baked in lightmapcapture.bake_lightmaps(context, receivers, bounces=bounces, texels_per_unit=24, sample_step=2):
                baked.install()
            lamp.on = False
        for _frame in range(SETTLE):
            image = drawn_image(context)
    Image.fromarray(image).save(os.path.join(out, '%s.png' % name))


def main(argv):
    arguments = argv[1:]
    scene = 'cornell'
    if '--scene' in arguments:
        at = arguments.index('--scene')
        scene = arguments[at + 1]
        del arguments[at:at + 2]
    out = os.path.join(arguments[0] if arguments else '.', scene)
    os.makedirs(out, exist_ok=True)
    children, _receivers, lamp = room(scene)
    atomicfiles.write_text(os.path.join(out, 'scene.json'), json.dumps(describe(children, lamp, scene), indent=1))
    only = set(arguments[1:])
    for name in SCENE_MODES[scene]:
        if not only or name in only:
            render(name, out, scene)
            print('rendered', scene, name, flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv))
