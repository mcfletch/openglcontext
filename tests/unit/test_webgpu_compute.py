"""Compute passes on the WebGPU device: a shader writes a buffer that is read back, and a compute pass writes a draw command a render pass reads."""
import numpy as np
import pytest

from OpenGLContext.renderapi import rhi
from OpenGLContext.render.device import (
    BindingKind, BindingLayout, BufferUsage, ComputePipelineDescription, PipelineDescription, ShaderStages,
    SourceProgram, TextureFormat, TextureUsage,
)
from OpenGLContext.testing.glcontext import webgpu_unavailable

DOUBLE = """
@group(0) @binding(0) var<storage, read> source: array<u32>;
@group(0) @binding(1) var<storage, read_write> result: array<u32>;
@group(0) @binding(2) var<storage, read_write> counter: array<atomic<u32>>;

@compute @workgroup_size(4)
fn double(@builtin(global_invocation_id) id: vec3<u32>) {
    if (id.x >= arrayLength(&source)) { return; }
    result[id.x] = source[id.x] * 2u;
    atomicAdd(&counter[0], 1u);
}
"""

GROUP = (
    BindingLayout(0, BindingKind.STORAGE, ShaderStages.COMPUTE),
    BindingLayout(1, BindingKind.STORAGE_READ_WRITE, ShaderStages.COMPUTE),
    BindingLayout(2, BindingKind.STORAGE_READ_WRITE, ShaderStages.COMPUTE),
)


@pytest.fixture
def device():
    reason = webgpu_unavailable()
    if reason:
        pytest.skip(reason)
    from OpenGLContext.renderapi.webgpu.device import WebGPUDevice

    made = WebGPUDevice.create()
    yield made
    made.close()


def read(device, buffer, count):
    return np.frombuffer(bytes(device.wgpu.queue.read_buffer(buffer.wgpu, 0, 4 * count)), np.uint32)


def test_a_compute_pass_writes_a_buffer_and_counts_in_an_atomic(device):
    source = device.create_buffer(BufferUsage.STORAGE, data=np.arange(10, dtype=np.uint32))
    result = device.create_buffer(BufferUsage.STORAGE | BufferUsage.COPY_SRC, size=40)
    counter = device.create_buffer(BufferUsage.STORAGE | BufferUsage.COPY_SRC, data=np.zeros(1, np.uint32))
    pipeline = device.create_compute_pipeline(ComputePipelineDescription(SourceProgram.of(DOUBLE, compute='double'), (GROUP,)))
    group = device.create_bind_group(pipeline, 0, [
        rhi.BufferBinding(0, source), rhi.BufferBinding(1, result), rhi.BufferBinding(2, counter)])
    frame = device.begin_frame()
    with frame.compute_pass() as encoder:
        encoder.set_pipeline(pipeline)
        encoder.set_bind_group(0, group)
        encoder.dispatch(3)
    device.submit(frame)
    assert read(device, result, 10).tolist() == [2 * n for n in range(10)]
    assert read(device, counter, 1).tolist() == [10]


def test_a_compute_pipeline_takes_override_constants(device):
    shader = """
override scale: f32 = 1.0;
@group(0) @binding(1) var<storage, read_write> result: array<f32>;
@compute @workgroup_size(1)
fn fill() { result[0] = scale; }
"""
    result = device.create_buffer(BufferUsage.STORAGE | BufferUsage.COPY_SRC, size=4)
    pipeline = device.create_compute_pipeline(ComputePipelineDescription(
        SourceProgram.of(shader, compute='fill'), ((BindingLayout(1, BindingKind.STORAGE_READ_WRITE, ShaderStages.COMPUTE),),), {'scale': 2.5}))
    group = device.create_bind_group(pipeline, 0, [rhi.BufferBinding(1, result)])
    frame = device.begin_frame()
    with frame.compute_pass() as encoder:
        encoder.set_pipeline(pipeline)
        encoder.set_bind_group(0, group)
        encoder.dispatch(1)
    device.submit(frame)
    assert np.frombuffer(bytes(device.wgpu.queue.read_buffer(result.wgpu, 0, 4)), np.float32)[0] == 2.5


def test_a_compute_pass_writes_the_command_of_an_indirect_draw(device):
    shader = """
@group(0) @binding(0) var<storage, read_write> command: array<u32>;
@compute @workgroup_size(1)
fn command_writer() { command[0] = 3u; command[1] = 5u; command[2] = 0u; command[3] = 0u; }

struct Out { @builtin(position) position: vec4<f32>, @location(0) shade: f32 }
@vertex fn vs(@builtin(vertex_index) vertex: u32, @builtin(instance_index) instance: u32) -> Out {
    var corners = array<vec2<f32>, 3>(vec2<f32>(-1.0, -1.0), vec2<f32>(3.0, -1.0), vec2<f32>(-1.0, 3.0));
    var out: Out;
    out.position = vec4<f32>(corners[vertex], 0.0, 1.0);
    out.shade = f32(instance + 1u) / 8.0;
    return out;
}
@fragment fn fs(input: Out) -> @location(0) vec4<f32> { return vec4<f32>(input.shade, 0.0, 0.0, 1.0); }
"""
    command = device.create_buffer(BufferUsage.STORAGE | BufferUsage.INDIRECT, size=16)
    compute = device.create_compute_pipeline(ComputePipelineDescription(
        SourceProgram.of(shader, compute='command_writer'), ((BindingLayout(0, BindingKind.STORAGE_READ_WRITE, ShaderStages.COMPUTE),),)))
    group = device.create_bind_group(compute, 0, [rhi.BufferBinding(0, command)])
    draw = device.create_pipeline(PipelineDescription(SourceProgram.of(shader, 'vs', 'fs'), color_formats=(TextureFormat.RGBA8_UNORM,)))
    target = device.create_texture(4, 4, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER | TextureUsage.COPY_SRC)
    frame = device.begin_frame()
    with frame.compute_pass() as encoder:
        encoder.set_pipeline(compute)
        encoder.set_bind_group(0, group)
        encoder.dispatch(1)
    with frame.render_pass(target, None) as encoder:
        encoder.set_pipeline(draw)
        encoder.draw_indirect(command)
    device.submit(frame)
    # The fifth instance is the last drawn and its shade is 5 / 8.
    assert device.read_texture(target, 0, 0)[0, 0, 0] == round(5 / 8 * 255)


def test_a_device_without_compute_says_so():
    class Bare(rhi.Frame):
        def stamp(self, timer, index):
            pass

        def resolve(self, timer, tag=None):
            pass

        def read_texels(self, reads):
            pass

        def copy_texture(self, *arguments, **named):
            pass

        def render_pass(self, *arguments, **named):
            pass

    with pytest.raises(rhi.DeviceUnavailable):
        Bare().compute_pass()


def test_a_frame_copies_a_range_of_one_buffer_to_another(device):
    usage = BufferUsage.STORAGE | BufferUsage.COPY_SRC
    source = device.create_buffer(usage, data=np.arange(8, dtype=np.uint32))
    destination = device.create_buffer(usage, data=np.zeros(8, dtype=np.uint32))
    frame = device.begin_frame()
    frame.copy_buffer(source, destination, 8, 8, 16)
    device.submit(frame)
    assert read(device, destination, 8).tolist() == [0, 0, 0, 0, 2, 3, 0, 0]


@pytest.mark.parametrize('size, source_offset, destination_offset', [(6, 0, 0), (8, 2, 0), (8, 0, 28), (64, 0, 0)])
def test_a_buffer_copy_outside_the_buffers_or_off_a_word_is_refused(device, size, source_offset, destination_offset):
    usage = BufferUsage.STORAGE | BufferUsage.COPY_SRC
    source = device.create_buffer(usage, size=32)
    destination = device.create_buffer(usage, size=32)
    frame = device.begin_frame()
    with pytest.raises(ValueError):
        frame.copy_buffer(source, destination, size, source_offset, destination_offset)
