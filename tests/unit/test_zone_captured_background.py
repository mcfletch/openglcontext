"""A zone's captured probe holds the scene's background at the colour it is drawn in."""

import numpy as np
import pytest

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context

SKY = (0.3, 0.45, 0.6)


def a_mirror_ball_in_an_open_zone():
    """A white metal sphere with nothing but the sky round it, inside a zone that captures the probe the sphere reflects."""
    return [
        basenodes.SimpleBackground(color=SKY),
        basenodes.NavigationInfo(headlight=False),
        basenodes.Viewpoint(position=(0, 0, 3), fieldOfView=0.8),
        basenodes.Shape(geometry=basenodes.Sphere(radius=0.6), appearance=basenodes.Appearance(
            material=basenodes.PhysicalMaterial(baseColor=(1, 1, 1), metallic=1.0, roughness=0.0))),
        basenodes.Zone(size=(5, 5, 8), settings=[basenodes.ZoneEnvironment(capture=True)]),
    ]


@pytest.mark.parametrize('api', ['gl', 'webgpu', 'vulkan'])
def test_a_mirror_reflects_a_colour_background_at_the_colour_it_is_drawn_in(api):
    reason = api_unavailable(api)
    if reason:
        pytest.skip(reason)
    with scene_context(a_mirror_ball_in_an_open_zone(), size=(64, 64), api=api, ibl='full') as context:
        for _ in range(6):
            image = drawn_image(context).astype(int)
    sky, ball = image[2, 2], image[32, 32]
    assert np.abs(sky - np.round(np.asarray(SKY) * 255)).max() <= 2, sky
    assert np.abs(ball - sky).max() <= 8, (ball, sky)
