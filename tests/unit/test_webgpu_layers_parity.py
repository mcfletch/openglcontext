"""The layer nodes (terrain, vegetation, particles, the overlay, splats, volumes) drawn on desktop GL and on WebGPU come out the same.

The scenes are in ``webgpu_layer_scenes.py``.  The comparison is the one of ``test_webgpu_parity.py``: the largest channel
difference allowed is 2 of 255, with a mean of 0.1 and 0.1% of the pixels over 1, unless a scene is listed here with the
tolerance its two rasterisers need.
"""
import numpy as np
import pytest

from OpenGLContext.testing.glcontext import api_unavailable
from tests.unit import webgpu_layer_scenes as scenes
from tests.unit.test_webgpu_parity import MAX_DIFFERENCE, MAX_MEAN, MAX_SHARE_OVER_ONE, render

#: Scenes whose pictures differ more than the default allows, as (largest difference, mean, share of pixels over 1).
#: A detail texture of a terrain is minified to a few texels a pixel, and the two rasterisers choose the mip level of a pixel from
#: slightly different derivatives, so the noise in the picture differs by a few levels over most of the picture.  A close view of
#: the same ground, where each texel is several pixels, matches to the default.
MINIFIED = (10, 2.5, 0.75)
TOLERANCE: dict[str, tuple[int, float, float]] = {name: MINIFIED for name in scenes.SCENES if name.startswith('terrain')}
TOLERANCE['terrain close to the ground'] = (3, 0.3, 0.02)


@pytest.fixture(autouse=True)
def both_apis_are_available():
    for api in ('gl', 'webgpu'):
        reason = api_unavailable(api)
        if reason:
            pytest.skip(reason)


@pytest.mark.parametrize('name', sorted(scenes.SCENES))
def test_the_picture_matches_desktop_gl(name):
    definition = scenes.DEFINITIONS.get(name, {})
    size = getattr(scenes, 'SIZES', {}).get(name, scenes.SIZE)
    desktop, desktop_errors = render('gl', scenes.SCENES[name](), size=size, **definition)
    webgpu, webgpu_errors = render('webgpu', scenes.SCENES[name](), size=size, **definition)
    assert not desktop_errors, 'the desktop render logged errors: %s' % (desktop_errors,)
    assert not webgpu_errors, 'the WebGPU render logged errors: %s' % (webgpu_errors,)
    assert desktop.any(), 'the desktop picture is empty'
    assert webgpu.any(), 'the WebGPU picture is empty: the scene draws nothing on WebGPU'
    largest, mean, share = TOLERANCE.get(name, (MAX_DIFFERENCE, MAX_MEAN, MAX_SHARE_OVER_ONE))
    difference = np.abs(desktop - webgpu).max(axis=2)
    assert difference.max() <= largest, '%s: the largest channel difference is %d' % (name, difference.max())
    assert float(difference.mean()) <= mean, '%s: the mean difference is %.3f' % (name, difference.mean())
    assert float((difference > 1).mean()) <= share, '%s: %.3f%% of the pixels differ by more than 1' % (name, 100 * (difference > 1).mean())
