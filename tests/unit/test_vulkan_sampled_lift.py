"""The rays of the sampled lights start off the surface by 0.1% of its distance from the eye, as the rays of the lights with their own do.

A ground 300 to 1500 metres from the eye is found from a depth buffer whose error there is larger than the 5 mm a ray would be lifted by,
so a ray toward a lamp that casts no shadow of its own starts under the ground and finds it.
"""
import math

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.passes import webgpurayshadows  # noqa: E402 after the skip
from OpenGLContext.scenegraph.basenodes import (  # noqa: E402 after the skip
    Appearance, Box, NavigationInfo, PointLight, Shape, Transform, Viewpoint,
)
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip

SIZE = (96, 96)


def ground_far_away():
    ground = Appearance(material=PhysicalMaterial(baseColor=(0.7, 0.7, 0.7), metallic=0.0, roughness=0.9))
    return [
        Viewpoint(position=(0.0, 300.0, 0.0), orientation=(1.0, 0.0, 0.0, -math.radians(45.0)), fieldOfView=0.5),
        NavigationInfo(headlight=False, visibilityLimit=3000.0),
        PointLight(location=(0.0, 400.0, -300.0), intensity=200000.0, attenuation=(0.0, 0.0, 1.0), radius=2000.0),
        Transform(translation=(0.0, -0.1, 0.0), children=[Shape(geometry=Box(size=(40000.0, 0.2, 40000.0)), appearance=ground)]),
    ]


def test_a_ground_far_from_the_eye_is_not_in_the_shadow_of_itself_under_a_sampled_light(monkeypatch):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    monkeypatch.setattr(webgpurayshadows, 'OWN_RAYS', 0)
    with scene_context(ground_far_away(), size=SIZE, api='vulkan', software=True, ibl='off', shadowing={'method': 'rays'}, quality={'temporalAA': 'off'}, lights={'sampleFrom': 1}) as context:
        if not context.windowsystem.device.ray_queries:
            pytest.skip('%s offers no ray queries' % (context.windowsystem.device.description,))
        for _ in range(4):
            picture = drawn_image(context).astype(float).mean(axis=2)
        assert not list(context.windowsystem.device.messages)
    middle = picture[24:72, 16:80]
    assert middle.mean() > 60, middle.mean()
    shut = np.mean(middle < 0.5 * np.median(middle))
    assert shut < 0.02, shut
