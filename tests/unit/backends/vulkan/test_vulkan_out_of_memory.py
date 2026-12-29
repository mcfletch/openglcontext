"""Where the driver has no memory: what is given back, where a resource goes instead, and what is logged."""
import logging

import pytest

pytest.importorskip('OpenGL.vk')

from OpenGL import vk  # noqa: E402 after the skip

from OpenGLContext.backends.vulkan import placement  # noqa: E402 after the skip
from OpenGLContext.render.device import BufferUsage, TextureFormat, TextureUsage  # noqa: E402 after the skip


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


#: 64 MB, which has a memory block to itself.
LARGE = (4096, 4096, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED | TextureUsage.COPY_SRC)
MEGABYTE = 1024 * 1024


def limited(device, monkeypatch, megabytes):
    """Give the VRAM of ``device`` room for ``megabytes``; its blocks in VRAM, each with its size."""
    held = []
    allocate, free = device.memory._allocate_block, device.memory._free_block

    def allocate_block(key, size):
        in_vram = device.memory_layout.types[key[0]].flags & placement.DEVICE_LOCAL
        if in_vram and sum(each for _block, each in held) + size > megabytes * MEGABYTE:
            raise vk.VkErrorOutOfDeviceMemory(vk.VK_ERROR_OUT_OF_DEVICE_MEMORY, 'vkAllocateMemory')
        block = allocate(key, size)
        if in_vram:
            held.append((block, size))
        return block

    def free_block(block):
        held[:] = [each for each in held if each[0] is not block]
        free(block)

    monkeypatch.setattr(device.memory, '_allocate_block', allocate_block)
    monkeypatch.setattr(device.memory, '_free_block', free_block)
    return held


def test_a_texture_is_given_the_memory_of_one_no_longer_used(open_vulkan_device, monkeypatch, caplog):
    with open_vulkan_device(memory='window') as device:
        held = limited(device, monkeypatch, 100)
        first = device.create_texture(*LARGE)
        device.timeline.submit([])
        del first
        with caplog.at_level(logging.WARNING):
            second = device.create_texture(*LARGE)
        assert second.width == 4096
        assert sum(size for _block, size in held) == 64 * MEGABYTE
        assert not caplog.records


def test_a_texture_the_vram_has_no_room_for_is_in_system_memory(open_vulkan_device, monkeypatch, caplog):
    with open_vulkan_device(memory='window') as device:
        held = limited(device, monkeypatch, 100)
        first = device.create_texture(*LARGE)
        with caplog.at_level(logging.WARNING):
            second = device.create_texture(*LARGE)
            third = device.create_texture(*LARGE)
        assert sum(size for _block, size in held) == 64 * MEGABYTE
        assert first is not second is not third
        # Said once, not for every texture.
        [message] = [record.getMessage() for record in caplog.records]
        assert 'system memory' in message


def test_a_buffer_the_vram_has_no_room_for_holds_its_data(open_vulkan_device, monkeypatch):
    with open_vulkan_device(memory='window') as device:
        limited(device, monkeypatch, 0)
        buffer = device.create_buffer(BufferUsage.STORAGE, data=b'abcdefgh')
        assert buffer.read(8) == b'abcdefgh'
