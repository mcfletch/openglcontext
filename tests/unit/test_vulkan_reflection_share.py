"""The traced reflections with half their pixels traced a frame (``rayTracedReflectionShare`` 2), in a checkerboard that swaps each frame.

A pixel the frame traces takes the ray it takes when every pixel traces, the others hold -1 in alpha, and the filter fills them in, so the
settled picture is the one every pixel's rays make but for the grain the filter leaves.
"""
import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext import renderoptions  # noqa: E402 after the skip
from OpenGLContext.passes import webgpudebug  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from tests.unit import test_vulkan_ray_reflections as reflections  # noqa: E402 after the skip

#: An odd half width (39), so that the last column of the compact target has a pixel to trace on one row and none on the next.
SIZE = (78, 64)


@pytest.fixture(autouse=True)
def validating(monkeypatch, built_at_once):
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


def first_samples(share):
    """The rays of the first frame, which reads no frame before, and the settled picture."""
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    with scene_context(reflections.scene(reflections.panel()), size=SIZE, api='vulkan', software=True, rayTracedReflections=True, ibl='off',
                       rayTracedReflectionShare=share) as context:
        device = context.windowsystem.device
        if not (device.ray_queries and device.texture_table_size):
            pytest.skip('%s offers no ray queries over a texture table' % (device.description,))
        drawn_image(context)
        samples = webgpudebug.read(context, 'reflections.traced').astype(float)
        picture = reflections.settled(context, 40)
        return samples, picture


def test_half_the_pixels_trace_the_rays_every_pixel_traces_and_the_rest_wait_for_the_filter():
    every, every_picture = first_samples(1)
    half, half_picture = first_samples(2)
    assert every.shape == half.shape
    rows, columns = np.indices(every.shape[:2])
    # The first frame's number is 0: the pixels whose row and column add to an even number trace.
    traced = (rows + columns) % 2 == 0
    np.testing.assert_array_equal(half[traced], every[traced])
    assert (half[~traced][..., 3] == -1.0).all()
    assert (every[..., 3] >= 0.0).all()
    # The panel is mirrored where it is with every pixel traced, and the filter leaves little of the checkerboard.
    seen = every_picture[..., 0] > 128
    assert seen.mean() > 0.02
    assert np.abs(half_picture - every_picture).mean() < 2.0, np.abs(half_picture - every_picture).mean()


def test_the_definition_takes_the_share_from_the_environment(monkeypatch):
    from OpenGLContext.contextdefinition import ContextDefinition

    monkeypatch.setenv('OPENGLCONTEXT_RAY_REFLECTION_SHARE', '2')
    renderoptions.reset_env_cache()
    assert ContextDefinition().rayTracedReflectionShare == 2
