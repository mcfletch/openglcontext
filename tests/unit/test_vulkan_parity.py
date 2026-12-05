"""The same scene drawn on desktop GL and on Vulkan comes out the same.

The cases, the harness and the tolerances are ``test_webgpu_parity``'s: Vulkan
runs the same raster pass and the same WGSL, translated to SPIR-V by naga.
Both pictures are made on the CPU rasterisers, llvmpipe and lavapipe.  The
Khronos validation layer watches where it is installed, and an error it logs
fails the case.
"""
import logging

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.backends.vulkan.shaders import translator_found  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import api_unavailable  # noqa: E402 after the skip
from tests.unit import test_webgpu_parity as parity  # noqa: E402 after the skip
from tests.unit import webgpu_scenes as scenes  # noqa: E402 after the skip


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
    """:func:`~tests.unit.test_webgpu_parity.render` on Vulkan, with the validation layer's errors among those logged."""
    layer = parity._Errors()
    logging.getLogger('OpenGL.vk.debug').addHandler(layer)
    try:
        image, errors = parity.render('vulkan', children, software=True, **named)
    finally:
        logging.getLogger('OpenGL.vk.debug').removeHandler(layer)
    return image, errors + layer.messages


@pytest.mark.parametrize('name', sorted(parity.CASES))
def test_the_picture_matches_desktop_gl(name):
    definition = scenes.DEFINITIONS.get(name, {})
    made = scenes.CONTEXTS.get(name)
    where = {'size': scenes.SIZES.get(name, scenes.SIZE), 'base': made() if made is not None else None}
    desktop, desktop_errors = parity.render('gl', parity.CASES[name](), **where, software=True, **definition)
    vulkan, vulkan_errors = render_vulkan(parity.CASES[name](), **where, **definition)
    assert not desktop_errors, 'the desktop render logged errors: %s' % (desktop_errors,)
    assert not vulkan_errors, 'the Vulkan render logged errors: %s' % (vulkan_errors[:5],)
    assert_the_pictures_match(name, desktop, vulkan)


def assert_the_pictures_match(name, desktop, vulkan):
    assert np.any(vulkan), 'the Vulkan picture is empty: the scene draws nothing on Vulkan'
    parity.assert_the_pictures_match(name, desktop, vulkan)
