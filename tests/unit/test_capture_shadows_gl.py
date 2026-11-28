"""A capture sees the sun's shadows all the way round the probe, whichever way the camera that asked for it faces (GL).

A roof slab shades the floor under it from a sun that shines straight down. The directional shadow maps are fitted to
a camera, and a cube capture looks in all six directions from a point that camera was moved to.
"""
import numpy as np
import pytest

from OpenGLContext.passes import lightmapcapture
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import scene_context

ENVIRONMENT = {'OPENGLCONTEXT_IBL': 'off', 'OPENGLCONTEXT_SHADOW_CASCADES': '2', 'OPENGLCONTEXT_TONE_MAPPING': 'none',
               'OPENGLCONTEXT_EXPOSURE': '1.0'}
FLOOR_FACE = 3
#: The point under the roof, and one in the open.
SHADED, OPEN = (0.0, 1.0, 0.0), (6.0, 1.0, 0.0)


def block(position, size):
    material = PhysicalMaterial(baseColor=(0.8, 0.8, 0.8), metallic=0.0, roughness=1.0)
    return basenodes.Transform(translation=position, children=[basenodes.Shape(
        appearance=basenodes.Appearance(material=material), geometry=basenodes.Box(size=size))])


def scene(turn):
    return [basenodes.NavigationInfo(headlight=False, type=['NONE']),
            basenodes.Viewpoint(position=(0.0, 1.0, 0.0), orientation=(0.0, 1.0, 0.0, turn)),
            basenodes.DirectionalLight(direction=(0.0, -1.0, 0.0), intensity=2.0),
            block((0.0, -0.1, 0.0), (30.0, 0.2, 30.0)), block((0.0, 3.0, 0.0), (6.0, 0.2, 6.0))]


def floor_seen(turn, centre, per_frame):
    with scene_context(scene(turn), size=(64, 64), environment=ENVIRONMENT) as context:
        faces = lightmapcapture.capture_cubes(context, [centre, (centre[0], centre[1], centre[2] + 0.001)], 24, per_frame=per_frame)
    return float(faces[0, FLOOR_FACE].mean())


@pytest.mark.parametrize('per_frame', [1, 2])
@pytest.mark.parametrize('turn', [0.0, np.pi / 2, np.pi])
def test_the_floor_under_a_roof_is_dark_in_a_capture_whichever_way_the_camera_faces(turn, per_frame):
    open_floor = floor_seen(turn, OPEN, per_frame)
    shaded_floor = floor_seen(turn, SHADED, per_frame)
    assert open_floor > 0.2
    assert shaded_floor < 0.1 * open_floor
