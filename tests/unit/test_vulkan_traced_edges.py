"""The half-size traced signals of a curved clear-coated panel against a render with a ray for each pixel.

A flattened sphere of paint under a mirror coat lies under a sky 3 times as bright as the sheet's, with traced reflections, shadows and
occlusion.  The picture at 128 by 96 is compared with the mean of each 2 by 2 pixels of the picture at 256 by 192, whose half-size rays
are one for each pixel of the first, after 30 frames each.  Over the panel, less the 6 pixels of its rim where the two pictures
differ by their edge coverage, the difference is the upsample's, the filter's and the accumulation's.
"""
import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from tests.unit import webgpu_light_scenes as scenes  # noqa: E402 after the skip

scipy_ndimage = pytest.importorskip('scipy.ndimage')


@pytest.fixture(autouse=True)
def available(monkeypatch):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


def drawn(size, with_hood=True, strength=3.0):
    with scene_context(scenes.coated_hood(with_hood, strength), size=size, api='vulkan', software=True, ibl='full', reflections={'method': 'rays'}, occlusion={'method': 'rays'}, shadowing={'method': 'rays'}, quality={'temporalAA': 'off'}, exposure=1.0, bloom=False) as context:
        device = context.windowsystem.device
        if not (device.ray_queries and device.texture_table_size):
            pytest.skip('%s offers no ray queries over a texture table' % (device.description,))
        for _frame in range(30):
            picture = drawn_image(context)
        assert not list(getattr(device, 'messages', []))
    return picture.astype(float)


def differences(strength):
    small = drawn((128, 96), strength=strength)
    panel = np.abs(small - drawn((128, 96), False, strength)).max(axis=2) > 8
    inside = scipy_ndimage.binary_erosion(panel, iterations=6)
    reference = drawn((256, 192), strength=strength).reshape(96, 2, 128, 2, 3).mean(axis=(1, 3))
    return np.abs(small - reference).max(axis=2)[inside]


@pytest.mark.parametrize('strength', [3.0, 1.0])
def test_the_panel_is_within_a_few_levels_of_the_picture_with_a_ray_for_each_pixel(strength):
    found = differences(strength)
    assert found.size > 200
    assert np.percentile(found, 99) < 30.0 and found.max() < 45.0, (np.percentile(found, 99), found.max())
