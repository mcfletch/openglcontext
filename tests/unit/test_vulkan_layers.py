"""The layer nodes drawn on Vulkan are the pictures WebGPU draws.

The two devices take the same Slang modules (``shaders/slang``), as SPIR-V and as WGSL, and both pictures are made on
lavapipe.  Both devices are given the mip levels the processor makes: a device's own differ from them by a
level or two of rounding, which moves pixels at the edges of the alpha cutouts (``test_vulkan_textures.py`` and
``test_vulkan_device.py`` hold the device's levels).  The scenes are ``webgpu_layer_scenes.py``'s, one or more for each module; ``test_webgpu_layers_parity.py``
compares WebGPU's with desktop GL's.  The Khronos validation layer watches where it is installed, and an error it
logs fails the case.
"""
import logging

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.backends.vulkan.device import VulkanDevice  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import api_unavailable  # noqa: E402 after the skip
from tests.unit import test_webgpu_parity as parity  # noqa: E402 after the skip
from tests.unit import webgpu_layer_scenes as scenes  # noqa: E402 after the skip

#: Scenes by the module they draw with.
SCENES = (
    'terrain of four layers', 'terrain casting a shadow',
    'tree meshes casting shadows', 'cards in fog', 'grass clumps',
    'additive sprites', 'x3d quads under a point light', 'sprites cut by a plane',
    'splats', 'splats in linear light', 'splats casting shadows', 'splats in bloom with the hill curve',
    'overlay of a panel of widgets', 'bitmap text', 'views ruled by a grid in fog',
)


@pytest.fixture(autouse=True)
def both_apis_are_available(monkeypatch):
    for api in ('webgpu', 'vulkan'):
        reason = api_unavailable(api, software=True)
        if reason:
            pytest.skip(reason)
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')
    monkeypatch.setattr(VulkanDevice, 'generates_mipmaps', False)


def render(api, name):
    made = scenes.CONTEXTS.get(name)
    layer = parity._Errors()
    logging.getLogger('OpenGL.vk.debug').addHandler(layer)
    try:
        image, errors = parity.render(
            api, scenes.SCENES[name](), size=scenes.SIZES.get(name, scenes.SIZE),
            base=made() if made is not None else None, software=True, **scenes.DEFINITIONS.get(name, {}))
    finally:
        logging.getLogger('OpenGL.vk.debug').removeHandler(layer)
    return image, errors + layer.messages


@pytest.mark.parametrize('name', SCENES)
def test_vulkan_draws_the_picture_webgpu_draws(name):
    webgpu, webgpu_errors = render('webgpu', name)
    vulkan, vulkan_errors = render('vulkan', name)
    assert not webgpu_errors, 'the WebGPU render logged errors: %s' % (webgpu_errors[:5],)
    assert not vulkan_errors, 'the Vulkan render logged errors: %s' % (vulkan_errors[:5],)
    assert np.any(vulkan), 'the Vulkan picture is empty'
    difference = np.abs(webgpu - vulkan).max(axis=2)
    assert not difference.any(), '%s: %d pixels differ, the largest by %d' % (name, (difference > 0).sum(), difference.max())
