"""Shadows traced by ray query in the raster pass of an ``api='vulkan'`` context (``rayTracedShadows``).

A floor seen from above, an occluder two units over its middle and a light at
45 degrees: the occluder's shadow lies on the floor to one side of it.
"""
import math

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.scenegraph.basenodes import (  # noqa: E402 after the skip
    Appearance, Box, DirectionalLight, NavigationInfo, PointLight, Shape, Transform, Viewpoint,
)
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable, webgpu_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip

SIZE = (64, 64)
#: The columns of the middle row that see the floor in the occluder's shadow, and out of it.
SHADED, LIT = 9, 55


def white():
    return Appearance(material=PhysicalMaterial(baseColor=(0.8, 0.8, 0.8), metallic=0.0, roughness=0.9))


def scene(light):
    return [
        Viewpoint(position=(0.0, 8.0, 0.0), orientation=(1.0, 0.0, 0.0, -math.pi / 2)),
        NavigationInfo(headlight=False),
        light,
        Transform(translation=(0.0, -0.1, 0.0), children=[Shape(geometry=Box(size=(12.0, 0.2, 12.0)), appearance=white())]),
        Transform(translation=(0.0, 2.0, 0.0), children=[Shape(geometry=Box(size=(2.0, 0.2, 2.0)), appearance=white())]),
    ]


def sun():
    return DirectionalLight(direction=(-1.0, -1.0, 0.0), intensity=2.0)


def lamp():
    return PointLight(location=(4.0, 6.0, 0.0), intensity=40.0, attenuation=(0.0, 0.0, 1.0), radius=100.0)


def drawn(api='vulkan', light=sun, children=None, **definition):
    """The middle row's brightness at the shaded and lit columns, and the picture."""
    reason = vulkan_unavailable(prefer='software') if api == 'vulkan' else webgpu_unavailable('software')
    if reason:
        pytest.skip(reason)
    with scene_context(children if children is not None else scene(light()), size=SIZE, api=api, software=True,
                       ibl='off', **definition) as context:
        for _ in range(3):
            picture = drawn_image(context)
        device = context.windowsystem.device
        if api == 'vulkan' and not device.ray_queries:
            pytest.skip('%s offers no ray queries' % (device.description,))
        messages = list(getattr(device, 'messages', []))
    assert not messages
    row = picture[SIZE[1] // 2].astype(float).mean(axis=1)
    return row[SHADED], row[LIT], picture.astype(int)


@pytest.fixture(autouse=True)
def validating(monkeypatch):
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


@pytest.mark.parametrize('light', [sun, lamp], ids=['sun', 'lamp'])
def test_the_occluder_shades_the_floor_beside_it(light):
    shaded, lit, _picture = drawn(light=light, rayTracedShadows=True)
    assert shaded < 0.6 * lit, (shaded, lit)


def test_with_shadows_off_the_floor_is_lit_throughout():
    shaded, lit, _picture = drawn(rayTracedShadows=True, shadows=False)
    assert shaded > 0.8 * lit, (shaded, lit)


def test_a_light_that_casts_no_shadow_casts_none():
    shaded, lit, _picture = drawn(
        light=lambda: DirectionalLight(direction=(-1.0, -1.0, 0.0), intensity=2.0, shadows=False), rayTracedShadows=True)
    assert shaded > 0.8 * lit, (shaded, lit)


def test_the_shadow_falls_where_the_shadow_maps_put_it():
    traced = drawn(rayTracedShadows=True)[2]
    mapped = drawn()[2]
    difference = np.abs(traced - mapped).max(axis=2)
    assert (difference > 30).mean() < 0.04, (difference > 30).mean()


def test_a_shadow_follows_the_occluder_that_moves():
    children = scene(sun())
    occluder = children[-1]
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', rayTracedShadows=True) as context:
        for _ in range(2):
            before = drawn_image(context).astype(float)
        if not context.windowsystem.device.ray_queries:
            pytest.skip('no ray queries')
        occluder.translation = (0.0, 2.0, 4.0)
        for _ in range(2):
            after = drawn_image(context).astype(float)
        assert not context.windowsystem.device.messages
    assert after[32, SHADED].mean() > 1.5 * before[32, SHADED].mean()


def test_a_device_with_no_ray_queries_draws_the_shadow_maps():
    shaded, lit, _picture = drawn(api='webgpu', rayTracedShadows=True)
    assert shaded < 0.6 * lit, (shaded, lit)


def test_repeated_shapes_cast_too():
    """Shapes drawn together as one instanced batch, which the pass keeps apart from its single draws."""
    children = scene(sun())
    occluder = Shape(geometry=Box(size=(2.0, 0.2, 2.0)), appearance=white())
    children[-1] = Transform(translation=(0.0, 2.0, 0.0), children=[occluder])
    children.extend(Transform(translation=(0.0, 2.0, 20.0 + 3.0 * number), children=[occluder]) for number in range(40))
    shaded, lit, _picture = drawn(children=children, rayTracedShadows=True)
    assert shaded < 0.6 * lit, (shaded, lit)
