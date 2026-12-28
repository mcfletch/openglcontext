"""What is logged where the driver has no memory for a texture."""
import logging

import pytest

pytest.importorskip('OpenGL.vk')

from OpenGL import vk  # noqa: E402 after the skip

from OpenGLContext.render.device import TextureFormat, TextureUsage  # noqa: E402 after the skip


def test_a_texture_that_gets_no_memory_logs_what_the_device_and_the_process_hold(open_vulkan_device, monkeypatch, caplog):
    with open_vulkan_device() as device:
        held = device.create_texture(64, 64, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED)

        def refused(*_arguments):
            raise vk.VkErrorOutOfDeviceMemory(vk.VK_ERROR_OUT_OF_DEVICE_MEMORY, 'vkAllocateMemory')

        monkeypatch.setattr(vk, 'vkAllocateMemory', refused)
        with caplog.at_level(logging.ERROR), pytest.raises(vk.VkErrorOutOfDeviceMemory):
            device.create_texture(8192, 8192, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED)
        monkeypatch.undo()
        [message] = [record.getMessage() for record in caplog.records if 'has no memory for' in record.getMessage()]
        assert '256 MB' in message and 'the device holds' in message and 'heap' in message
        print(message)
        assert held is not None
