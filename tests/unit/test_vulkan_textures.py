"""The pictures of an ``api='vulkan'`` context get their mip levels on the device."""
import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.passes import webgpuscene  # noqa: E402 after the skip
from OpenGLContext.scenegraph import basenodes  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from tests.unit import webgpu_scenes as scenes  # noqa: E402 after the skip


@pytest.fixture(autouse=True)
def available(monkeypatch):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


def test_a_texture_is_given_its_levels_by_the_device(monkeypatch):
    monkeypatch.setattr(webgpuscene, 'mip_chain', lambda texels: pytest.fail('the levels were made by the processor'))
    pattern = np.array([0xFF0000, 0x00FF00, 0x0000FF, 0xFFFF00] * 16).tolist()
    texture = basenodes.PixelTexture(image=[8, 8, 3, *pattern])
    shape = basenodes.Shape(appearance=basenodes.Appearance(material=basenodes.Material(), texture=texture),
                            geometry=basenodes.Box(size=(2.5, 2.5, 2.5)))
    with scene_context([scenes.sun(), shape], size=(32, 32), api='vulkan', software=True, ibl='off') as context:
        picture = drawn_image(context)
        held = context._webgpuPass._textures[texture][2]
        assert held.mip_levels == 4
        assert picture[16, 16, :3].max() > 40
        assert not context.windowsystem.device.messages
