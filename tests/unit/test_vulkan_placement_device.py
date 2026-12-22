"""A device with memory of its own places what a shader reads in device-local memory, which the host reaches through copies.

The device is asked to place its buffers as a discrete GPU's are (``placement='discrete'``); on lavapipe the device-local memory type is
also host-visible, so the buffers are not read or written in place although they could be, and every path a copy takes is taken.
"""
import shutil

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.backends.vulkan.device import VulkanDevice  # noqa: E402 after the skip
from OpenGLContext.backends.vulkan.placement import Kind  # noqa: E402 after the skip
from OpenGLContext.render.device import (  # noqa: E402 after the skip
    BindingKind, BindingLayout, BufferBinding, BufferHint, BufferUsage, ComputePipelineDescription, ShaderStage, ShaderStages, ShaderStageSource,
    SourceProgram, ProgramDescription)
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip

DOUBLE = """#version 450
layout(local_size_x = 4) in;
layout(set = 0, binding = 0, std430) buffer Values { uint values[]; };
void main() { values[gl_GlobalInvocationID.x] *= 2u; }
"""


@pytest.fixture(scope='module')
def device():
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    made = VulkanDevice.create('software', validation=True, placement='discrete')
    yield made
    made.close()
    assert not made.messages


def test_the_kinds_of_buffers_a_device_with_memory_of_its_own_makes(device):
    assert device.discrete
    assert device.create_buffer(BufferUsage.STORAGE, 64).kind is Kind.DEVICE
    assert device.create_buffer(BufferUsage.VERTEX | BufferUsage.COPY_DST, 64).kind is Kind.DEVICE
    assert device.create_buffer(BufferUsage.COPY_SRC, 64).kind is Kind.STAGING
    assert device.create_buffer(BufferUsage.COPY_DST, 64).kind is Kind.READBACK
    assert device.create_buffer(BufferUsage.STORAGE, 64, hint=BufferHint.STREAM).kind is Kind.STREAM


def test_a_device_that_shares_its_memory_places_every_buffer_as_it_always_did():
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    made = VulkanDevice.create('software', placement='unified')
    try:
        assert not made.discrete
        assert {made.create_buffer(usage, 64).kind for usage in (BufferUsage.STORAGE, BufferUsage.COPY_SRC, BufferUsage.UNIFORM)} == {Kind.HOST}
    finally:
        made.close()


def test_the_placement_is_one_of_three_words():
    with pytest.raises(ValueError, match='placement'):
        VulkanDevice.create('software', placement='fast')


@pytest.mark.parametrize('size', [64, 7, 1, 4101])
def test_a_new_device_local_buffer_holds_its_data_and_zeros_after_it(device, size):
    data = np.arange(1, 6, dtype=np.uint8)
    made = device.create_buffer(BufferUsage.STORAGE, size, data=data[:min(5, size)])
    assert made._view is None  # noqa: SLF001 the host does not reach it in place
    assert made.read(size) == bytes(data[:min(5, size)]) + bytes(size - min(5, size))


def test_a_write_to_a_device_local_buffer_is_read_back_and_an_unaligned_range_leaves_the_rest(device):
    made = device.create_buffer(BufferUsage.STORAGE, 32, data=np.full(32, 9, np.uint8))
    made.write(np.array([1, 2, 3], np.uint8), 5)
    assert made.read(32) == bytes([9] * 5 + [1, 2, 3] + [9] * 24)
    assert made.read(4, 6) == bytes([2, 3, 9, 9])


def test_a_device_local_buffer_is_written_by_a_shader_and_read_back(device):
    if not (shutil.which('glslangValidator') or shutil.which('glslang')):
        pytest.skip('no GLSL to SPIR-V compiler')
    values = device.create_buffer(BufferUsage.STORAGE, data=np.arange(4, dtype=np.uint32))
    pipeline = device.create_compute_pipeline(ComputePipelineDescription(
        program=SourceProgram(ProgramDescription((ShaderStageSource(ShaderStage.COMPUTE, DOUBLE),))),
        bind_groups=((BindingLayout(0, BindingKind.STORAGE_READ_WRITE, ShaderStages.COMPUTE),),)))
    group = device.create_bind_group(pipeline, 0, [BufferBinding(0, values)])
    for _ in range(2):
        frame = device.begin_frame()
        with frame.compute_pass() as encoder:
            encoder.set_pipeline(pipeline)
            encoder.set_bind_group(0, group)
            encoder.dispatch(1)
        device.submit(frame)
    assert list(np.frombuffer(values.read(16), np.uint32)) == [0, 4, 8, 12]
    values.write(np.array([5], np.uint32), 0)
    assert list(np.frombuffer(values.read(16), np.uint32)) == [5, 4, 8, 12]


def test_an_enlarged_device_local_buffer_begins_with_what_the_buffer_held(device):
    made = device.create_buffer(BufferUsage.STORAGE, data=np.arange(1, 5, dtype=np.uint32))
    bigger = device.enlarge_buffer(made, 64)
    assert list(np.frombuffer(bigger.read(16), np.uint32)) == [1, 2, 3, 4]


def test_a_texture_read_back_through_a_device_that_places_its_buffers_apart(device):
    from OpenGLContext.render.device import TextureFormat, TextureUsage
    texels = np.arange(2 * 2 * 4, dtype=np.uint8).reshape(2, 2, 4)
    texture = device.create_texture(2, 2, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED | TextureUsage.COPY_DST | TextureUsage.COPY_SRC)
    texture.write(texels)
    assert (device.read_texture(texture) == texels).all()
