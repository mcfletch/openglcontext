"""The same scene drawn on desktop GL and on WebGPU comes out the same.

Both draw the scene with the engine's own camera, lights and material factors,
with image-based light off (the analytic sky scenes ask for it) and the shadow
cascades pinned (GL adapts the count to the frame rate).  The two
pictures are compared pixel by pixel.  Measured in this suite on the CPU
rasterisers (llvmpipe for GL, lavapipe for WebGPU), 37 of the first 51 cases are
identical, text, the analytic sky and seven of the nine shadow scenes among them;
the bloom scenes are within 1, and so are the 15 material map scenes except the
emissive map, which differs by 2 on 0.01% of its pixels.  The 8 instancing scenes are within 1 except
the spheres among glass, which differs by 2 on 0.03% of its pixels.  Outside the
line scenes the largest difference of any channel is 2 of 255 (the moved shapes, on 0.01% of their pixels) and the
mean is under 0.08: two shader compilers round the last bit of a float
differently (the 11 prefiltered-probe scenes and the face-set scene are within 1, with a mean under 0.01, the 20 glass scenes are within 1, 16 of them identical, and the 13 transparency scenes identical), and a sky's gradient is interpolated at 1 level apart on about 6%
of its pixels.  Line scenes differ at the end pixels of a segment, 1 or 2
pixels a scene, where the two rasterisers' end rules disagree.  The tolerance
allows 2, a mean of 0.1, and 0.1% of the pixels differing by more than 1, so a
change in the lighting maths fails and a compiler's rounding does not.
"""

import logging

import numpy as np
import pytest

from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit import webgpu_scenes as scenes

MAX_DIFFERENCE = 2
MAX_MEAN = 0.1
MAX_SHARE_OVER_ONE = 0.001
#: Scenes of lines, and how many pixels may differ by more than MAX_DIFFERENCE.  GL ends a
#: line by the diamond-exit rule and Vulkan by its own, so a segment's end pixel is lit
#: by one and not the other: measured 1 to 2 pixels per scene, at segment ends only.
LINE_END_PIXELS = {'solid lines': 4, 'coloured lines': 4, 'lines in front of a box': 4}
#: Scenes whose pixels differ by 1 over much of the picture, and the mean difference allowed: a colour blended
#: at a fraction or taken through a half float is rounded to 8 bits one way by one rasteriser and the other by
#: the other.  The largest difference stays 1 of 255.
ROUNDED_MEAN = {'transparent background': 1.0, 'cube background of part transparent sides': 1.0,
                'hdr background with the hill curve': 1.0}


class _Errors(logging.Handler):
    """The engine's ERROR records during a render."""

    def __init__(self):
        super().__init__(logging.ERROR)
        self.messages = []

    def emit(self, record):
        self.messages.append('%s: %s' % (record.name, record.getMessage()[:400]))


def render(api, children, **definition):
    """The last of three frames as ints, and the errors the engine logged drawing them."""
    errors = _Errors()
    root = logging.getLogger('OpenGLContext')
    root.addHandler(errors)
    definition = {'ibl': 'off', 'shadowCascades': 2, **definition}
    try:
        with scene_context(children, size=scenes.SIZE, api=api, **definition) as context:
            image = None
            for _ in range(3):
                image = drawn_image(context)
    finally:
        root.removeHandler(errors)
    return image.astype(int), errors.messages


@pytest.fixture(autouse=True)
def no_environment_is_left_registered():
    """An HDRBackground registers its panorama as the image-based light's environment for the process."""
    from OpenGLContext.passes import ibl

    yield
    ibl.set_equirect_env(None)


@pytest.fixture(autouse=True)
def both_apis_are_available():
    for api in ('gl', 'webgpu'):
        reason = api_unavailable(api)
        if reason:
            pytest.skip(reason)


CASES = {**scenes.SCENES, **scenes.EXTRA_SCENES}


@pytest.mark.parametrize('name', sorted(CASES))
def test_the_picture_matches_desktop_gl(name):
    definition = scenes.DEFINITIONS.get(name, {})
    desktop, desktop_errors = render('gl', CASES[name](), **definition)
    webgpu, webgpu_errors = render('webgpu', CASES[name](), **definition)
    assert not desktop_errors, 'the desktop render logged errors: %s' % (desktop_errors,)
    assert not webgpu_errors, 'the WebGPU render logged errors: %s' % (webgpu_errors,)
    assert_the_pictures_match(name, desktop, webgpu)


def assert_the_pictures_match(name, desktop, webgpu):
    assert desktop.any(), 'the desktop picture is empty'
    assert webgpu.any(), 'the WebGPU picture is empty: the scene draws nothing on WebGPU'
    difference = np.abs(desktop - webgpu).max(axis=2)
    if name in LINE_END_PIXELS:
        assert int((difference > MAX_DIFFERENCE).sum()) <= LINE_END_PIXELS[name], (
            '%s: %d pixels differ by more than %d' % (name, (difference > MAX_DIFFERENCE).sum(), MAX_DIFFERENCE))
        assert float(difference.mean()) <= MAX_MEAN
        return
    assert difference.max() <= MAX_DIFFERENCE, (
        '%s: the largest channel difference is %d' % (name, difference.max()))
    assert float((difference > 1).mean()) <= MAX_SHARE_OVER_ONE
    if name in ROUNDED_MEAN:
        assert difference.max() <= 1, '%s: the rounding differs by 1 and no more' % name
    assert float(difference.mean()) <= ROUNDED_MEAN.get(name, MAX_MEAN)


def test_a_face_set_lights_the_scene_as_it_does_on_desktop_gl(tmp_path, monkeypatch):
    """``OPENGLCONTEXT_ENV_CUBEMAP`` names six faces, which both APIs read as the probe's environment."""
    from PIL import Image

    ramp = np.linspace(30, 250, 128, dtype=np.uint8)
    for index, suffix in enumerate(('RT', 'LF', 'UP', 'DN', 'FR', 'BK')):
        pixels = np.zeros((128, 128, 3), np.uint8)
        pixels[..., 0] = ramp[None, :] if index % 2 == 0 else ramp[::-1][None, :]
        pixels[..., 1] = ramp[:, None]
        pixels[..., 2] = 40 + 35 * index
        Image.fromarray(pixels).save(str(tmp_path / ('sky_%s.png' % suffix)))
    monkeypatch.setenv('OPENGLCONTEXT_ENV_CUBEMAP', str(tmp_path / 'sky_'))
    name = 'probe of the studio and a sun'
    desktop, desktop_errors = render('gl', scenes.SCENES[name](), ibl='full')
    webgpu, webgpu_errors = render('webgpu', scenes.SCENES[name](), ibl='full')
    assert not desktop_errors and not webgpu_errors
    assert_the_pictures_match(name, desktop, webgpu)
    monkeypatch.delenv('OPENGLCONTEXT_ENV_CUBEMAP')
    plain, _ = render('webgpu', scenes.SCENES[name](), ibl='full')
    assert np.abs(plain - webgpu).max() > 20, 'the face set changed what the probe lights'
