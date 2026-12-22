"""The noise of traced reflections of a rough ground under many small, very bright lights, with the filter that averages it away.

A rippled ground of roughness 0.3 lies under 20 bulbs (``webgpu_light_scenes.rippled_ground``) and is drawn with the temporal resolve off.
Each frame is compared with the mean of 32 frames of the same view over the lower half of the picture: the root mean square of the
difference, in levels of 255, is the noise of one frame.  A bulb in a rough lobe is found by a ray in a few, so the rays alone are
grain, and the filter holds it to a fraction of a level.
"""
import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.passes import webgpureflections  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from tests.unit import webgpu_light_scenes as scenes  # noqa: E402 after the skip

SIZE = (128, 96)
WARM, MEAN, SINGLE = 8, 32, 4


@pytest.fixture(autouse=True)
def available(monkeypatch):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


def noise(roughness=0.3):
    """The root mean square difference of each of the first ``SINGLE`` of ``MEAN`` frames from their mean, over the lower half."""
    pictures = []
    with scene_context(scenes.rippled_ground(roughness=roughness), size=SIZE, api='vulkan', software=True, ibl='off', temporalAA='off',
                       rayTracedReflections=True, exposure=1.0, bloom=False) as context:
        device = context.windowsystem.device
        if not (device.ray_queries and device.texture_table_size):
            pytest.skip('%s offers no ray queries over a texture table' % (device.description,))
        for number in range(WARM + MEAN):
            picture = drawn_image(context).astype(float)
            if number >= WARM:
                pictures.append(picture)
        assert not list(getattr(device, 'messages', []))
    mean = np.mean(pictures, axis=0)
    region = (slice(SIZE[1] // 2, SIZE[1]), slice(0, SIZE[0]))
    return float(np.mean([np.sqrt(np.mean((each[region] - mean[region]) ** 2)) for each in pictures[:SINGLE]]))


def test_a_frame_of_filtered_reflections_is_within_a_level_and_a_half_of_the_mean_of_many():
    assert noise() < 1.5


def test_without_the_filter_a_frame_is_many_levels_from_the_mean(monkeypatch):
    monkeypatch.setattr(webgpureflections, 'FILTER', False)
    assert noise() > 10.0
