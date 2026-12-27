"""A surface narrower than the sampled shadows' 2 x 2 blocks is shadowed as what surrounds it is.

The sampled lights' shadows are found at half the frame's size, from a normal taken from the depth.  On a rail about a pixel
wide that normal is the rail's and the floor's mixed, and a sample can face no light at all: it has no share to give, and the
rail behind a wall must not take that as the light reaching it.
"""
import math

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.passes import webgpurayshadows  # noqa: E402 after the skip
from OpenGLContext.scenegraph.basenodes import (  # noqa: E402 after the skip
    Box, NavigationInfo, PointLight, Shape, Transform, Viewpoint,
)
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from tests.unit.webgpu_light_scenes import floor, stone  # noqa: E402 after the skip

SIZE = (192, 192)


def rails_behind_a_wall(wall=True):
    """Rails about a pixel wide on a floor seen from above, lit from the side past a wall that is out of the view."""
    rails = [Transform(translation=(0.0, 0.05, -2.4 + 0.4 * number), rotation=(0.0, 1.0, 0.0, 0.03 + 0.02 * number),
                       children=[Shape(geometry=Box(size=(6.0, 0.03, 0.03)), appearance=stone())])
             for number in range(13)]
    children = [
        Viewpoint(position=(0.0, 9.0, 0.0), orientation=(1.0, 0.0, 0.0, -math.pi / 2)), NavigationInfo(headlight=False),
        PointLight(location=(12.0, 6.0, 0.0), intensity=300.0, attenuation=(0.0, 0.0, 1.0), radius=100.0),
        floor(), *rails]
    if wall:
        children.append(Transform(translation=(5.0, 4.0, 0.0), children=[Shape(geometry=Box(size=(0.2, 8.0, 20.0)), appearance=stone())]))
    return children


def drawn(monkeypatch, **named):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    monkeypatch.setattr(webgpurayshadows, 'OWN_RAYS', 0)
    with scene_context(rails_behind_a_wall(**named), size=SIZE, api='vulkan', software=True, ibl='off', shadowing={'method': 'rays'}, quality={'temporalAA': 'off'}, lights={'sampleFrom': 1},
                       bloom=False) as context:
        if not context.windowsystem.device.ray_queries:
            pytest.skip('%s offers no ray queries' % (context.windowsystem.device.description,))
        for _ in range(4):
            picture = drawn_image(context).astype(float).mean(axis=2)
        assert not list(context.windowsystem.device.messages)
    return picture[32:160, 32:160]


def test_the_rails_and_floor_are_lit_where_nothing_stands_between(monkeypatch):
    assert drawn(monkeypatch, wall=False).mean() > 40


def test_no_rail_behind_the_wall_is_lit(monkeypatch):
    picture = drawn(monkeypatch)
    lit = np.count_nonzero(picture > np.median(picture) + 24)
    assert lit == 0, '%d pixels lit through the wall, the brightest %.0f' % (lit, picture.max())
