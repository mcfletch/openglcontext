"""The noise of the traced shadows and reflections of a frame lit by many lights, with the filters that average it away.

A column beside a neon strip over a rough floor under 40 coloured bulbs (``webgpu_light_scenes.lit_column``) is drawn with the temporal
resolve off.  Each frame is compared with the mean of many frames of the same view, over the column and the floor: the root mean square
of the difference, in levels of 255, is the noise of one frame.  Every light is shaded (``lights.sampleFrom`` 0), so that the noise is that of the
shadows and the reflections alone; ``test_webgpu_lightselect.py`` measures the choice among the lights.
"""
import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.passes import webgpurayshadows  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from tests.unit import webgpu_light_scenes as scenes  # noqa: E402 after the skip
from OpenGLContext.rendersettings import merged

SIZE = (128, 96)
WARM, MEAN, SINGLE = 8, 24, 4


@pytest.fixture(autouse=True)
def available(monkeypatch):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


def regions(shape):
    """The column, and the floor before it, as slices of a picture of ``shape``."""
    height, width = shape[:2]
    return ((slice(height // 6, 5 * height // 6), slice(11 * width // 32, 21 * width // 32)),
            (slice(17 * height // 24, height), slice(0, width)))


def frames(bulbs=40, **definition):
    """The pictures of ``MEAN`` frames of the column scene, the temporal resolve off, after ``WARM`` frames."""
    pictures = []
    fields = dict(reflections={'method': 'rays'}, shadowing={'method': 'rays'}, quality={'temporalAA': 'off'}, lights={'emissive': True, 'emissiveThreshold': 3.0, 'sampleFrom': 0},
                  bloom=False)
    fields = merged(fields, definition)
    with scene_context(scenes.lit_column(bulbs), size=SIZE, api='vulkan', software=True, ibl='off', **fields) as context:
        for number in range(WARM + MEAN):
            picture = drawn_image(context).astype(float)
            if number >= WARM:
                pictures.append(picture)
        assert not context.windowsystem.device.messages
    return pictures


def noise(pictures):
    """The root mean square difference of each of the first ``SINGLE`` pictures from their mean, over the column and over the floor."""
    mean = np.mean(pictures, axis=0)
    found = []
    for region in regions(mean.shape):
        found.append(float(np.mean([np.sqrt(np.mean((each[region] - mean[region]) ** 2)) for each in pictures[:SINGLE]])))
    return tuple(found), mean


def test_a_frame_of_filtered_shadows_is_within_a_level_and_a_half_of_the_mean_of_many():
    (column, floor), _mean = noise(frames())
    assert column < 1.5 and floor < 1.5, (column, floor)


def test_without_the_filter_a_frame_is_many_levels_from_the_mean(monkeypatch):
    monkeypatch.setattr(webgpurayshadows, 'FILTER_STEPS', ())
    (column, floor), _mean = noise(frames())
    assert column > 6.0 and floor > 10.0, (column, floor)


def test_the_filtered_frames_have_the_mean_of_a_ray_for_each_light(monkeypatch):
    """28 bulbs: with a ray each, which is as many as one ray each allows, and with all of them sampled and filtered."""
    monkeypatch.setattr(webgpurayshadows, 'OWN_RAYS', 32)
    _noise, exact = noise(frames(28))
    monkeypatch.setattr(webgpurayshadows, 'OWN_RAYS', 0)
    _noise, filtered = noise(frames(28))
    for region in regions(filtered.shape):
        assert abs(filtered[region].mean() - exact[region].mean()) < 2.0, (filtered[region].mean(), exact[region].mean())


def test_a_frame_of_filtered_reflections_is_within_a_third_of_a_level_of_the_mean_of_many():
    (column, floor), _mean = noise(frames(shadowing={'method': 'maps'}))
    assert floor < 0.3, (column, floor)
