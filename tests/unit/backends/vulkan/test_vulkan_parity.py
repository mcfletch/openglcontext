"""The same scene drawn on desktop GL and on Vulkan comes out the same.

The cases, the harness and the tolerances are those of ``tests.helpers.webgpu_parity``: Vulkan
runs the same raster pass and the same WGSL, translated to SPIR-V by naga.
Both pictures are made on the CPU rasterisers, llvmpipe and lavapipe.  The
Khronos validation layer watches where it is installed, and an error it logs
fails the case.

The glass scenes of :data:`ACCEPTED_ON_VULKAN` are compared with an accepted Vulkan
picture in place of desktop GL's (:func:`test_the_glass_matches_its_accepted_vulkan_picture`).
``python -m tests.unit.backends.vulkan.test_vulkan_parity --accept`` draws them on lavapipe and writes
the pictures, which are reviewed beside desktop GL's before they are committed.
"""
import logging
import os
import sys

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.backends.vulkan.shaders import translator_found  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import api_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.paths import tests_root
from tests.helpers import webgpu_parity as parity  # noqa: E402 after the skip
from tests.helpers import scenes  # noqa: E402 after the skip

#: Glass in front of a striped wall, which it refracts and blurs: each pixel of the sphere is a trilinear read of the backdrop's mip
#: chain at a fractional level.  The weights of that read are quantised to the device's sub-texel and mipmap precision, which Vulkan
#: and GL leave to the implementation, so two devices put a pixel of the sphere a level or three apart.  Measured: llvmpipe's GL and
#: lavapipe's Vulkan of Mesa 25.2 within 1; RADV's Vulkan from lavapipe's by up to 3 on up to 4.4% of the picture (rough glass), as
#: far as from llvmpipe's GL; on Windows, Mesa 26.3's lavapipe and an NVIDIA card's Vulkan from desktop GL by up to 2 on up to 1.3%.
#: The difference follows the device, so these cases hold Vulkan's glass to the picture lavapipe drew and was accepted, under the
#: limits every other case is held to: a change to Vulkan's refraction fails them, and desktop GL's picture is no part of the check.
ACCEPTED_ON_VULKAN = ('clear glass', 'rough glass', 'scaled glass', 'two panes of glass')
#: Where the accepted pictures are: the reference images' ``vulkan_parity`` folder.
ACCEPTED_DIRECTORY = os.path.join(str(tests_root(__file__)), 'reference_images', 'vulkan_parity')


@pytest.fixture(autouse=True)
def no_environment_is_left_registered():
    """An HDRBackground registers its panorama as the image-based light's environment for the process."""
    from OpenGLContext.passes import ibl

    yield
    ibl.set_equirect_env(None)


@pytest.fixture(autouse=True)
def both_apis_are_available(monkeypatch):
    if not translator_found():
        pytest.skip('no WGSL to SPIR-V translator (naga)')
    for api in ('gl', 'vulkan'):
        reason = api_unavailable(api, software=True)
        if reason:
            pytest.skip(reason)
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


def render_vulkan(children, **named):
    """:func:`~tests.helpers.webgpu_parity.render` on Vulkan, with the validation layer's errors among those logged."""
    layer = parity.Errors()
    logging.getLogger('OpenGL.vk.debug').addHandler(layer)
    try:
        image, errors = parity.render('vulkan', children, software=True, **named)
    finally:
        logging.getLogger('OpenGL.vk.debug').removeHandler(layer)
    return image, errors + layer.messages


where_drawn = parity.where_drawn


def accepted_path(name):
    return os.path.join(ACCEPTED_DIRECTORY, name.replace(' ', '_') + '.png')


@pytest.mark.parametrize('name', parity.by_case(sorted(set(parity.CASES) - set(ACCEPTED_ON_VULKAN))))
def test_the_picture_matches_desktop_gl(name):
    desktop, desktop_errors = parity.desktop_picture(name)
    vulkan, vulkan_errors = render_vulkan(parity.CASES[name](), **where_drawn(name))
    assert not desktop_errors, 'the desktop render logged errors: %s' % (desktop_errors,)
    assert not vulkan_errors, 'the Vulkan render logged errors: %s' % (vulkan_errors[:5],)
    assert_the_pictures_match(name, desktop, vulkan)


@pytest.mark.parametrize('name', ACCEPTED_ON_VULKAN)
def test_the_glass_matches_its_accepted_vulkan_picture(name):
    """Refracted glass is held to the Vulkan picture accepted for it (:data:`ACCEPTED_ON_VULKAN` has the reason)."""
    from PIL import Image

    path = accepted_path(name)
    assert os.path.exists(path), (
        'no accepted Vulkan picture of %r at %s: python -m tests.unit.backends.vulkan.test_vulkan_parity --accept %r draws it on lavapipe; '
        'review it beside desktop GL\'s before committing it' % (name, path, name))
    vulkan, vulkan_errors = render_vulkan(parity.CASES[name](), **where_drawn(name))
    assert not vulkan_errors, 'the Vulkan render logged errors: %s' % (vulkan_errors[:5],)
    accepted = np.asarray(Image.open(path).convert('RGB')).astype(int)
    assert_the_pictures_match(name, accepted, vulkan[..., :3])


def assert_the_pictures_match(name, desktop, vulkan):
    assert np.any(vulkan), 'the Vulkan picture is empty: the scene draws nothing on Vulkan'
    parity.assert_the_pictures_match(name, desktop, vulkan)


def accept(names):
    """Draw each named case of :data:`ACCEPTED_ON_VULKAN` on lavapipe and on llvmpipe; write the Vulkan picture as the accepted one
    and print how far it is from desktop GL's."""
    from PIL import Image

    os.makedirs(ACCEPTED_DIRECTORY, exist_ok=True)
    for name in names:
        if name not in ACCEPTED_ON_VULKAN:
            raise SystemExit('%r has no accepted Vulkan picture: the cases are %s' % (name, ', '.join(ACCEPTED_ON_VULKAN)))
        vulkan, errors = parity.render('vulkan', parity.CASES[name](), software=True, **where_drawn(name))
        if errors:
            raise SystemExit('the Vulkan render of %r logged errors: %s' % (name, errors[:5]))
        desktop, _ = parity.render('gl', parity.CASES[name](), software=True, **where_drawn(name))
        difference = np.abs(desktop - vulkan).max(axis=2)
        Image.fromarray(np.clip(vulkan[..., :3], 0, 255).astype(np.uint8)).save(accepted_path(name))
        print('%s: %s (desktop GL: largest %d, mean %.3f, %.2f%% over 1)' % (
            name, accepted_path(name), difference.max(), difference.mean(), 100.0 * (difference > 1).mean()))


if __name__ == '__main__':
    if sys.argv[1:2] != ['--accept']:
        raise SystemExit('usage: python -m tests.unit.backends.vulkan.test_vulkan_parity --accept [CASE ...]')
    accept(sys.argv[2:] or ACCEPTED_ON_VULKAN)


def test_a_layer_keeps_its_skys_light_under_a_layer_that_has_no_background():
    alone, errors = render_vulkan(scenes.layers_document(scenes.SKY_LIT_LAYER), ibl='full')
    stacked, more = render_vulkan(scenes.sky_lit_layer_under_another(), ibl='full')
    assert not errors and not more, (errors + more)[:5]
    middle = (alone.shape[0] // 2, alone.shape[1] // 2)
    assert int(alone[middle][2]) > 100
    assert abs(int(stacked[middle][2]) - int(alone[middle][2])) <= 2


def test_a_turned_sky_is_reflected_turned():
    drawn, errors = parity.render('gl', scenes.turned_sky(), ibl='full', software=True)
    device, more = render_vulkan(scenes.turned_sky(), ibl='full')
    assert not errors and not more, (errors + more)[:5]
    difference = np.abs(drawn[..., :3].astype(int) - device[..., :3])
    assert difference.mean() < 1.5


def test_a_movies_frames_are_drawn_as_they_change(monkeypatch):
    from OpenGLContext.scenegraph.basenodes import Appearance, Box, Shape
    from OpenGLContext.scenegraph.movietexture import MovieTexture
    from OpenGLContext.testing.scenes import drawn_image, scene_context

    shown = [1, np.zeros((8, 8, 4), np.uint8)]
    shown[1][:] = (255, 0, 0, 255)
    monkeypatch.setattr(MovieTexture, 'hostFrame', lambda self, context: (shown[0], shown[1]))
    screen = Shape(geometry=Box(size=(4, 4, 0.1)), appearance=Appearance(texture=MovieTexture()))
    with scene_context([screen], size=(32, 32), api='vulkan', software=True, ibl='off') as context:
        for _ in range(3):
            first = drawn_image(context)[16, 16, :3].astype(int)
        shown[0], shown[1] = 2, np.zeros((8, 8, 4), np.uint8)
        shown[1][:] = (0, 255, 0, 255)
        for _ in range(2):
            second = drawn_image(context)[16, 16, :3].astype(int)
    assert first[0] > 100 > first[1], first
    assert second[1] > 100 > second[0], second
