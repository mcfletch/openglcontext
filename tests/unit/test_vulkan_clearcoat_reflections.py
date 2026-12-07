"""A clear-coated surface seen in traced reflections: where a ray meets something it shows what a ray that misses shows.

A floor with a mirror coat over a rough base lies under a uniform environment, and a wall of the radiance of that environment stands
behind it.  The floor reflects the same light whether a ray meets the wall or leaves for the environment, so the picture with the wall
is the picture without it.  The reflection is traced with the weight of the two layers together and the roughness of the lobe they
share, which is the coat's where the coat reflects most.
"""
import math

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.scenegraph.basenodes import (  # noqa: E402 after the skip
    Appearance, Box, NavigationInfo, Shape, Transform, Viewpoint,
)
from OpenGLContext.scenegraph.hdrbackground import HDRBackground  # noqa: E402 after the skip
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip

SIZE = (64, 64)
#: The radiance of the environment and of the wall.
ENVIRONMENT, WALL = 0.5, 0.5
#: The rows of the floor that reflect the wall, from near the horizon to near the camera.
ROWS = (40, 44, 50, 58)


@pytest.fixture(autouse=True)
def available(monkeypatch):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


def scene(wall, roughness=0.55):
    floor = Appearance(material=PhysicalMaterial(baseColor=(0.02, 0.02, 0.02), metallic=0.0, roughness=roughness,
                                                 clearcoat=1.0, clearcoatRoughness=0.03))
    children = [
        HDRBackground(image=np.full((8, 16, 3), ENVIRONMENT, np.float32)),
        Viewpoint(position=(0.0, 0.6, 6.0), orientation=(1.0, 0.0, 0.0, -math.radians(4.0))),
        NavigationInfo(headlight=False),
        Transform(translation=(0.0, -0.1, 0.0), children=[Shape(geometry=Box(size=(60.0, 0.2, 60.0)), appearance=floor)]),
    ]
    if wall:
        lit = Appearance(material=PhysicalMaterial(baseColor=(0.0, 0.0, 0.0), emissiveColor=(wall, wall, wall)))
        children.append(Transform(translation=(0.0, 4.0, -9.0), children=[Shape(geometry=Box(size=(60.0, 8.0, 0.2)), appearance=lit)]))
    return children


def drawn(wall, **definition):
    with scene_context(scene(wall, definition.pop('roughness', 0.55)), size=SIZE, api='vulkan', software=True, ibl='full',
                       rayTracedReflections=True, temporalAA='off', exposure=1.0, **definition) as context:
        device = context.windowsystem.device
        if not (device.ray_queries and device.texture_table_size):
            pytest.skip('%s offers no ray queries over a texture table' % (device.description,))
        for _frame in range(8):
            picture = drawn_image(context)
        assert not list(getattr(device, 'messages', []))
    return picture.astype(float)


def test_a_coated_floor_reflects_a_wall_as_it_reflects_the_environment_of_the_same_radiance():
    open_sky, walled = drawn(0.0), drawn(WALL)
    for row in ROWS:
        assert abs(walled[row, 32, 0] - open_sky[row, 32, 0]) < 3.0, (row, walled[row, 32], open_sky[row, 32])


def test_the_agreement_holds_over_a_smooth_base():
    open_sky, walled = drawn(0.0, roughness=0.1), drawn(WALL, roughness=0.1)
    for row in ROWS:
        assert abs(walled[row, 32, 0] - open_sky[row, 32, 0]) < 3.0, (row, walled[row, 32], open_sky[row, 32])
