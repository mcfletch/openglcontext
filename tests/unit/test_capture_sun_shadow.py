"""The sun is kept out of a closed room by the probe captures of WebGPU and Vulkan, as by desktop GL's."""
import numpy as np
import pytest

from OpenGLContext.passes.device import framedraws
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.lightprobegrid import LightProbeGrid
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import drawn_image

SIZE = (96, 96)


def slab(size, translation):
    material = PhysicalMaterial(baseColor=(0.8, 0.8, 0.8), metallic=0.0, roughness=1.0)
    shape = basenodes.Shape(geometry=basenodes.Box(size=size), appearance=basenodes.Appearance(material=material))
    return basenodes.Transform(translation=translation, children=[shape])


def closed_room(z):
    """The six walls of a room four units across, about ``(0, 0, z)``."""
    walls = [((4.6, 0.3, 4.6), (0.0, -1.65, 0.0)), ((4.6, 0.3, 4.6), (0.0, 1.65, 0.0)),
             ((0.3, 3.0, 4.0), (-2.15, 0.0, 0.0)), ((0.3, 3.0, 4.0), (2.15, 0.0, 0.0)),
             ((4.0, 3.0, 0.3), (0.0, 0.0, -2.15)), ((4.0, 3.0, 0.3), (0.0, 0.0, 2.15))]
    return [slab(size, (x, y, z + along)) for size, (x, y, along) in walls]


def two_rooms():
    """Two closed rooms far apart under one high sun, seen from inside one of them. One grid has its probes in both and
    captures them in one batch, so each room is far from the middle the capture cascades surround."""
    return [
        basenodes.NavigationInfo(headlight=False),
        basenodes.SimpleBackground(color=(0.0, 0.0, 0.0)),
        basenodes.Viewpoint(position=(0.0, 0.0, 29.5)),
        basenodes.DirectionalLight(direction=(-0.2, -1.0, -0.1), intensity=12.0, shadows=True),
        *closed_room(-28.0),
        *closed_room(28.0),
        LightProbeGrid(size=(3.0, 2.0, 56.0), resolution=(2, 2, 2), probesPerFrame=8),
    ]


@pytest.mark.parametrize('api', ['webgpu', 'vulkan'])
def test_no_sunlight_reaches_the_probes_of_a_closed_room(api, scene_context):
    with scene_context(two_rooms(), size=SIZE, api=api, shadowCascades=3,
                       environment={'OPENGLCONTEXT_RENDERER': 'pbr', 'OPENGLCONTEXT_IBL': 'off'}) as context:
        for _ in range(20):
            picture = drawn_image(context)
    brightest = int(np.asarray(picture)[..., :3].max())
    assert brightest < 20, 'the closed, unlit room is lit to %d' % brightest


@pytest.mark.parametrize('api', ['webgpu', 'vulkan'])
def test_probes_are_not_left_lit_by_a_room_that_was_still_being_built(api, scene_context, monkeypatch):
    """A device pass makes a scene's shapes over several frames. With one shape made a frame, the walls arrive one by one."""
    for name in ('LOADING_SECONDS', 'STATIC_SECONDS', 'STATIC_FREE_SECONDS'):
        monkeypatch.setattr(framedraws, name, 0.0)
    with scene_context(two_rooms(), size=SIZE, api=api, shadowCascades=3,
                       environment={'OPENGLCONTEXT_RENDERER': 'pbr', 'OPENGLCONTEXT_IBL': 'off'}) as context:
        for _ in range(40):
            picture = drawn_image(context)
    brightest = int(np.asarray(picture)[..., :3].max())
    assert brightest < 20, 'the closed, unlit room is lit to %d' % brightest
