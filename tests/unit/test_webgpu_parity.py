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
differently (the 28 MultiTexture, 13 texture projector and 7 specular-glossiness scenes are within 1, with a mean under 0.22, the 11 prefiltered-probe scenes and the face-set scene are within 1, with a mean under 0.01, the 20 glass scenes are within 1, 19 of them identical, and the 13 transparency scenes identical), and a sky's gradient is interpolated at 1 level apart on about 6%
of its pixels.  Line scenes differ at the end pixels of a segment, 1 or 2
pixels a scene, where the two rasterisers' end rules disagree.  The tolerance
allows 2, a mean of 0.1, and 0.1% of the pixels differing by more than 1, so a
change in the lighting maths fails and a compiler's rounding does not.
"""


import numpy as np
import pytest

from tests.unit import webgpu_mirror_scenes as mirror_scenes
from tests.unit import webgpu_lod_scenes as lod_scenes
from tests.helpers import scenes
from tests.unit import webgpu_water_scenes as water_scenes
from tests.unit import webgpu_zone_scenes as zone_scenes
from tests.helpers.webgpu_parity import CASES, assert_the_pictures_match, by_case, desktop_picture, render, where_drawn

pytestmark = pytest.mark.needs_api('gl', 'webgpu', software=True)


@pytest.fixture(autouse=True)
def no_environment_is_left_registered():
    """An HDRBackground registers its panorama as the image-based light's environment for the process."""
    from OpenGLContext.passes import ibl

    yield
    ibl.set_equirect_env(None)


scenes.DEFINITIONS.update(zone_scenes.DEFINITIONS)
scenes.DEFINITIONS.update(mirror_scenes.DEFINITIONS)
scenes.DEFINITIONS.update(water_scenes.DEFINITIONS)
scenes.DEFINITIONS.update(lod_scenes.DEFINITIONS)


@pytest.mark.parametrize('name', by_case(sorted(CASES)))
def test_the_picture_matches_desktop_gl(name):
    desktop, desktop_errors = desktop_picture(name)
    webgpu, webgpu_errors = render('webgpu', CASES[name](), software=True, **where_drawn(name))
    assert not desktop_errors, 'the desktop render logged errors: %s' % (desktop_errors,)
    assert not webgpu_errors, 'the WebGPU render logged errors: %s' % (webgpu_errors,)
    assert_the_pictures_match(name, desktop, webgpu)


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
    desktop, desktop_errors = render('gl', scenes.SCENES[name](), ibl='full', software=True)
    webgpu, webgpu_errors = render('webgpu', scenes.SCENES[name](), ibl='full', software=True)
    assert not desktop_errors and not webgpu_errors
    assert_the_pictures_match(name, desktop, webgpu)
    monkeypatch.delenv('OPENGLCONTEXT_ENV_CUBEMAP')
    plain, _ = render('webgpu', scenes.SCENES[name](), ibl='full', software=True)
    assert np.abs(plain - webgpu).max() > 20, 'the face set changed what the probe lights'
