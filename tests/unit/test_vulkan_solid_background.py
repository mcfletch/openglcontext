"""A SimpleBackground's colour is what a frame on Vulkan is cleared to."""
import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.scenegraph.basenodes import SimpleBackground, Shape, Box  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip


def corner(colour):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    scene = [SimpleBackground(color=colour), Shape(geometry=Box(size=(0.2, 0.2, 0.2)))]
    with scene_context(scene, size=(64, 64), api='vulkan', software=True, ibl='off', quality={'temporalAA': 'off'}, bloom=False) as context:
        for _ in range(3):
            picture = drawn_image(context)
    return picture[2, 2].astype(int)


def test_a_blue_background_clears_the_frame_blue():
    assert np.array_equal(corner((0.0, 0.0, 1.0)), [0, 0, 255])


def test_a_grey_background_clears_the_frame_grey():
    assert abs(corner((0.5, 0.5, 0.5)) - 128).max() <= 2
