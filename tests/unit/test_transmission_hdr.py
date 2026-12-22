"""Glass in a frame drawn as linear HDR for the bloom composite.

A transmissive surface reads the opaque picture behind it. In a frame drawn for
the display that picture is sRGB-encoded and is decoded as it is read; in a
frame drawn as linear HDR (bloom, and every screen-space option, draw one) it
is linear already. Glass passes the same light either way.
"""
import numpy as np
import pytest

from OpenGLContext.passes import renderpass, transmission
from OpenGLContext.testing.glcontext import api_unavailable, gl_available
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit import webgpu_scenes as scenes


def _centre(api, bloom, glass):
    with scene_context([*scenes.stripes(), glass], size=(48, 48), api=api, ibl='off',
                       transmission='full', bloom=bloom) as context:
        for _ in range(2):
            image = drawn_image(context)
    return image[20:28, 20:28].reshape(-1, image.shape[2])[:, :3].astype(float).mean(axis=0)


def _skip_without(api):
    reason = api_unavailable(api) if api != 'gl' else (None if gl_available() else 'no GL')
    if reason:
        pytest.skip(reason)


def _backdrop_format(api, bloom):
    with scene_context([*scenes.stripes(), scenes.glass()], size=(48, 48), api=api, ibl='off',
                       transmission='full', bloom=bloom) as context:
        for _ in range(2):
            drawn_image(context)
        if api == 'gl':
            buffers = renderpass.FLAT._transmission_backdrops.buffers  # noqa: SLF001 the pass's own backdrops, which this test is about
            return [buffer.tex.format for buffer in buffers.values()]
        return [context._webgpuPass._backdrop.texture.format]  # noqa: SLF001 likewise


@pytest.mark.parametrize('api', ['gl', 'webgpu'])
def test_the_backdrop_of_a_bloom_frame_keeps_light_past_one(api):
    """Half floats where the frame is linear HDR; 8 bits a channel where it is drawn for the display."""
    _skip_without(api)
    assert all(each in transmission.FLOAT_FORMATS for each in _backdrop_format(api, True))
    assert not any(each in transmission.FLOAT_FORMATS for each in _backdrop_format(api, False))


@pytest.mark.parametrize('api', ['gl', 'webgpu'])
@pytest.mark.parametrize('glass', [scenes.glass, lambda: scenes.glass(
    attenuationColor=(0.98, 0.67, 0.37), attenuationDistance=0.5)], ids=['clear', 'absorbing'])
def test_glass_passes_the_same_light_in_a_bloom_frame(api, glass):
    _skip_without(api)
    plain = _centre(api, False, glass())
    bloomed = _centre(api, True, glass())
    assert plain.max() > 40, plain
    assert np.abs(bloomed - plain).max() < 0.15 * plain.max(), (plain, bloomed)
