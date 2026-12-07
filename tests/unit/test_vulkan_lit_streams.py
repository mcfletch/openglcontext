"""The points and lines of a ``PBRMesh`` with normals on an ``api='vulkan'`` context, lit as the mesh's triangles are.

A disc drawn as a large point and a pair of lines of vertex normals toward a light or away from it, under one directional light:
what they show depends on the normal and on the direction of the light.
"""
import math

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.scenegraph import pbrmesh  # noqa: E402 after the skip
from OpenGLContext.scenegraph.basenodes import (  # noqa: E402 after the skip
    Appearance, DirectionalLight, NavigationInfo, PointProperties, Shape, Viewpoint,
)
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip

SIZE = (64, 64)


@pytest.fixture(autouse=True)
def available(monkeypatch):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


def point(normal):
    mesh = pbrmesh.PBRMesh(positions=np.array([[0.0, 0.0, 0.0]], 'f'), normals=np.array([normal], 'f'), draw_mode=pbrmesh.POINTS)
    appearance = Appearance(material=PhysicalMaterial(baseColor=(0.8, 0.8, 0.8), metallic=0.0, roughness=0.8),
                            pointProperties=PointProperties(pointSizeScaleFactor=30.0, pointSizeMinValue=30.0, pointSizeMaxValue=30.0))
    return Shape(geometry=mesh, appearance=appearance)


def lines(normal):
    mesh = pbrmesh.PBRMesh(positions=np.array([[-0.6, -0.1, 0.0], [0.6, -0.1, 0.0], [-0.6, 0.1, 0.0], [0.6, 0.1, 0.0]], 'f'),
                           normals=np.array([normal] * 4, 'f'), draw_mode=pbrmesh.LINES)
    return Shape(geometry=mesh, appearance=Appearance(material=PhysicalMaterial(baseColor=(0.8, 0.8, 0.8), metallic=0.0, roughness=0.8)))


def picture(shape, light=(0.0, 0.0, -1.0)):
    children = [Viewpoint(position=(0.0, 0.0, 3.0)), NavigationInfo(headlight=False), DirectionalLight(direction=light, intensity=3.0), shape]
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', temporalAA='off', toneMapping='none') as context:
        for _frame in range(3):
            found = drawn_image(context)
        assert not list(getattr(context.windowsystem.device, 'messages', []))
    return found.astype(float)


def brightest(found):
    return found.max()


def test_a_point_whose_normal_faces_the_light_is_brighter_than_one_that_turns_from_it():
    toward, away = picture(point((0.0, 0.0, 1.0))), picture(point((0.0, 0.0, -1.0)))
    assert brightest(toward) > 100, brightest(toward)
    assert brightest(toward) > 3.0 * brightest(away) + 20.0, (brightest(toward), brightest(away))


def test_a_point_is_dimmer_as_its_normal_turns_across_the_light():
    faced, slanted = picture(point((0.0, 0.0, 1.0))), picture(point((math.sin(1.2), 0.0, math.cos(1.2))))
    assert brightest(slanted) < 0.7 * brightest(faced), (brightest(faced), brightest(slanted))


def test_lines_are_lit_by_their_normals_and_the_direction_of_the_light():
    facing = picture(lines((0.0, 0.0, 1.0)))
    turned = picture(lines((0.0, 0.0, 1.0)), light=(0.0, -1.0, -0.2))
    assert brightest(facing) > 100, brightest(facing)
    assert brightest(turned) < 0.5 * brightest(facing), (brightest(facing), brightest(turned))
