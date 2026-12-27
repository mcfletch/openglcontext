"""The render device interface over Vulkan: small pictures read back, with the validation layer watching.

The drawing cases are those of ``test_rhi_webgpu.py`` with the shader in
Vulkan GLSL.  They run on lavapipe or a GPU, whichever
``OPENGLCONTEXT_VULKAN_ADAPTER`` and ``LIBGL_ALWAYS_SOFTWARE`` choose, and are
skipped where there is no Vulkan 1.3 device, no ``OpenGL.vk`` or no GLSL
compiler.
"""

import gc
import os
import subprocess
import sys

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.backends.vulkan import adapters as vulkan_adapters  # noqa: E402 after the skip
from OpenGLContext.backends.vulkan import device as vulkan_device  # noqa: E402 after the skip
from OpenGLContext.backends.vulkan import formats as vulkan_formats  # noqa: E402 after the skip
from OpenGLContext.backends.vulkan import submission  # noqa: E402 after the skip
from OpenGLContext.backends.vulkan.adapters import choose_adapter  # noqa: E402 after the skip
from OpenGLContext.backends.vulkan.device import VulkanDevice  # noqa: E402 after the skip
from OpenGLContext.backends.vulkan.shaders import translator_found  # noqa: E402 after the skip
from OpenGLContext.debug.passlog import PassLog  # noqa: E402 after the skip
from OpenGLContext.render.framelist import FrameList  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import (  # noqa: E402 after the skip
    VULKAN_MEMORY, glsl_compiler_unavailable, software_unavailable, vulkan_memory_id, vulkan_unavailable)
from OpenGLContext.render.device import (  # noqa: E402 after the skip
    BindingKind, BindingLayout, BlendState, BufferBinding, BufferUsage, CompareFunction,
    ComputePipelineDescription, CullMode, DepthState, DeviceClosed, DeviceUnavailable, FrontFace,
    PipelineDescription, ProgramDescription, SamplerBinding, ShaderStage, ShaderStages, ShaderStageSource,
    SourceProgram, TextureBinding, TextureFormat, TextureTableBinding, TextureUsage, VertexAttribute, VertexFormat, VertexLayout,
)

VERTEX = """#version 450
layout(location = 0) in vec3 position;
layout(location = 1) in vec4 colour;
layout(location = 2) in vec2 uv;
layout(location = 0) out vec4 shade;
layout(location = 1) out vec2 at;
void main() { gl_Position = vec4(position, 1.0); shade = colour; at = uv; }
"""

FLAT = """#version 450
layout(set = 0, binding = 0) uniform Frame { vec4 tint; } frame;
layout(location = 0) in vec4 shade;
layout(location = 0) out vec4 result;
void main() { result = shade * frame.tint; }
"""

SAMPLED = """#version 450
layout(set = 1, binding = 0) uniform texture2D picture;
layout(set = 1, binding = 1) uniform sampler filtering;
layout(location = 1) in vec2 at;
layout(location = 0) out vec4 result;
void main() { result = texture(sampler2D(picture, filtering), at); }
"""

#: Writes each texel's column and row, as bytes, to a storage image.
NUMBER = """#version 450
layout(local_size_x = 8, local_size_y = 8) in;
layout(set = 0, binding = 0, rgba8) uniform writeonly image2D picture;
void main() {
    ivec2 at = ivec2(gl_GlobalInvocationID.xy);
    if (any(greaterThanEqual(at, imageSize(picture)))) return;
    imageStore(picture, at, vec4(vec2(at) / 255.0, 0.0, 1.0));
}
"""

DOUBLE = """#version 450
layout(local_size_x = 4) in;
layout(set = 0, binding = 0, std430) buffer Values { uint values[]; };
void main() { values[gl_GlobalInvocationID.x] *= 2u; }
"""


def program(fragment):
    return SourceProgram(ProgramDescription((
        ShaderStageSource(ShaderStage.VERTEX, VERTEX), ShaderStageSource(ShaderStage.FRAGMENT, fragment))))


def vertices(*rows):
    return np.array(rows, dtype=np.float32)


def quad(z, colour):
    return vertices((-1, -1, z, *colour, 0, 1), (1, -1, z, *colour, 1, 1),
                    (1, 1, z, *colour, 1, 0), (-1, 1, z, *colour, 0, 0))


INDICES = np.array([0, 1, 2, 0, 2, 3], dtype=np.uint32)
LAYOUT = VertexLayout(stride=36, attributes=(
    VertexAttribute(VertexFormat.FLOAT32X3, 0, 0),
    VertexAttribute(VertexFormat.FLOAT32X4, 12, 1),
    VertexAttribute(VertexFormat.FLOAT32X2, 28, 2),
))
LAYOUT_NO_UV = VertexLayout(stride=36, attributes=LAYOUT.attributes[:2])
GROUPS = (
    (BindingLayout(0, BindingKind.UNIFORM, ShaderStages.GRAPHICS),),
    (BindingLayout(0, BindingKind.TEXTURE, ShaderStages.FRAGMENT),
     BindingLayout(1, BindingKind.SAMPLER, ShaderStages.FRAGMENT)),
)


def required():
    """Skip where there is no Vulkan device."""
    reason = vulkan_unavailable()
    if reason:
        pytest.skip(reason)


def required_compiler():
    """Skip where GLSL cannot be compiled to SPIR-V, for a test that makes a pipeline."""
    reason = glsl_compiler_unavailable()
    if reason:
        pytest.skip(reason)


def required_software():
    """Skip where there is no software Vulkan device, for a test that creates one by name."""
    reason = software_unavailable('vulkan')
    if reason:
        pytest.skip(reason)


@pytest.fixture(scope='module', params=VULKAN_MEMORY, ids=vulkan_memory_id)
def shared(request):
    required_compiler()
    required()
    device = VulkanDevice.create(validation=True, memory=request.param)
    yield device
    device.close()
    assert not device.messages


@pytest.fixture
def device(shared):
    before = len(shared.messages)
    yield shared
    assert not shared.messages[before:], 'the validation layer reported errors'


def draw(device, meshes, size=(8, 8), clear=(0.0, 0.0, 0.0, 1.0)):
    """Each ``(pipeline, vertices, indices, groups)`` drawn in order; the picture read back."""
    color = device.create_texture(*size, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER | TextureUsage.COPY_SRC)
    depth = device.create_texture(*size, TextureFormat.DEPTH24, TextureUsage.RENDER)
    frame = device.begin_frame()
    with frame.render_pass(color, depth, clear=clear) as pass_:
        for pipeline, verts, indices, groups in meshes:
            pass_.set_pipeline(pipeline)
            for index, group in enumerate(groups):
                pass_.set_bind_group(index, group)
            pass_.set_vertex_buffer(0, device.create_buffer(BufferUsage.VERTEX, data=verts))
            pass_.set_index_buffer(device.create_buffer(BufferUsage.INDEX, data=indices))
            pass_.draw_indexed(len(indices))
    device.submit(frame)
    return device.read_texture(color)


def pipeline_of(device, fragment=FLAT, groups=GROUPS[:1], **named):
    return device.create_pipeline(PipelineDescription(
        program=program(fragment), vertex_layouts=(LAYOUT,), bind_groups=groups,
        color_formats=(TextureFormat.RGBA8_UNORM,), depth_format=TextureFormat.DEPTH24, **named))


def tint(device, pipeline, colour=(1, 1, 1, 1)):
    buffer = device.create_buffer(BufferUsage.UNIFORM, data=np.array(colour, np.float32))
    return device.create_bind_group(pipeline, 0, [BufferBinding(0, buffer)])


class TestDrawing:
    def test_a_quad_covers_the_target_in_its_colour(self, device):
        pipeline = pipeline_of(device)
        picture = draw(device, [(pipeline, quad(0.5, (1, 0, 0, 1)), INDICES, [tint(device, pipeline)])])
        assert picture.shape == (8, 8, 4)
        assert (picture == [255, 0, 0, 255]).all()

    def test_the_clear_colour_shows_where_nothing_is_drawn(self, device):
        assert (draw(device, [], clear=(0.0, 0.0, 1.0, 1.0)) == [0, 0, 255, 255]).all()

    def test_the_first_row_read_is_the_top(self, device):
        pipeline = pipeline_of(device)
        top = vertices((-1, 0, 0.5, 1, 0, 0, 1, 0, 0), (1, 0, 0.5, 1, 0, 0, 1, 0, 0),
                       (1, 1, 0.5, 1, 0, 0, 1, 0, 0), (-1, 1, 0.5, 1, 0, 0, 1, 0, 0))
        picture = draw(device, [(pipeline, top, INDICES, [tint(device, pipeline)])])
        assert tuple(picture[1, 4]) == (255, 0, 0, 255)
        assert tuple(picture[6, 4]) == (0, 0, 0, 255)

    def test_a_nearer_quad_hides_a_farther_one_whatever_the_order(self, device):
        pipeline = pipeline_of(device, depth=DepthState(write=True, compare=CompareFunction.LESS))
        group = tint(device, pipeline)
        near, far = quad(0.2, (0, 1, 0, 1)), quad(0.8, (1, 0, 0, 1))
        for order in ((near, far), (far, near)):
            picture = draw(device, [(pipeline, each, INDICES, [group]) for each in order])
            assert (picture == [0, 255, 0, 255]).all()

    def test_alpha_blending(self, device):
        opaque = pipeline_of(device, depth=DepthState(write=True, compare=CompareFunction.LESS))
        glass = pipeline_of(device, depth=DepthState(write=False, compare=CompareFunction.LESS),
                            blend=BlendState.alpha_over())
        picture = draw(device, [
            (opaque, quad(0.8, (1, 0, 0, 1)), INDICES, [tint(device, opaque)]),
            (glass, quad(0.2, (0, 0, 1, 0.5)), INDICES, [tint(device, glass)]),
        ])
        assert abs(int(picture[4, 4, 0]) - 128) <= 1
        assert abs(int(picture[4, 4, 2]) - 128) <= 1

    def test_a_sampled_texture_is_read_by_nearest_filtering(self, device):
        pipeline = pipeline_of(device, SAMPLED, GROUPS)
        texels = np.array([[[255, 0, 0, 255], [0, 255, 0, 255]],
                           [[0, 0, 255, 255], [255, 255, 255, 255]]], np.uint8)
        texture = device.create_texture(2, 2, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED | TextureUsage.COPY_DST)
        texture.write(texels)
        sampled = device.create_bind_group(
            pipeline, 1, [TextureBinding(0, texture), SamplerBinding(1, device.create_sampler('nearest', 'clamp'))])
        picture = draw(device, [(pipeline, quad(0.5, (1, 1, 1, 1)), INDICES, [tint(device, pipeline), sampled])])
        assert tuple(picture[1, 1]) == (255, 0, 0, 255)
        assert tuple(picture[1, 6]) == (0, 255, 0, 255)
        assert tuple(picture[6, 1]) == (0, 0, 255, 255)
        assert tuple(picture[6, 6]) == (255, 255, 255, 255)

    def test_back_faces_can_be_culled(self, device):
        pipeline = pipeline_of(device, cull=CullMode.BACK, front_face=FrontFace.CCW)
        group = tint(device, pipeline)
        back = INDICES.reshape(-1, 3)[:, ::-1].ravel().copy()
        mesh = quad(0.5, (1, 0, 0, 1))
        assert (draw(device, [(pipeline, mesh, INDICES, [group])]) == [255, 0, 0, 255]).all()
        assert (draw(device, [(pipeline, mesh, back, [group])]) == [0, 0, 0, 255]).all()

    def test_dynamic_offsets_read_two_blocks_of_one_buffer(self, device):
        groups = ((BindingLayout(0, BindingKind.UNIFORM, ShaderStages.GRAPHICS, dynamic=True),),)
        pipeline = pipeline_of(device, groups=groups)
        alignment = device.uniform_alignment
        blocks = bytearray(alignment * 2)
        blocks[0:16] = np.array([1, 0, 0, 1], np.float32).tobytes()
        blocks[alignment:alignment + 16] = np.array([0, 1, 0, 1], np.float32).tobytes()
        buffer = device.create_buffer(BufferUsage.UNIFORM, data=bytes(blocks))
        group = device.create_bind_group(pipeline, 0, [BufferBinding(0, buffer, size=16)])
        color = device.create_texture(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER)
        depth = device.create_texture(8, 8, TextureFormat.DEPTH24, TextureUsage.RENDER)
        left = vertices((-1, -1, 0.5, 1, 1, 1, 1, 0, 0), (0, -1, 0.5, 1, 1, 1, 1, 0, 0),
                        (0, 1, 0.5, 1, 1, 1, 1, 0, 0), (-1, 1, 0.5, 1, 1, 1, 1, 0, 0))
        right = left + np.array([1, 0, 0, 0, 0, 0, 0, 0, 0], np.float32)
        frame = device.begin_frame()
        with frame.render_pass(color, depth) as pass_:
            pass_.set_pipeline(pipeline)
            for offset, mesh in ((0, left), (alignment, right)):
                pass_.set_bind_group(0, group, offsets=(offset,))
                pass_.set_vertex_buffer(0, device.create_buffer(BufferUsage.VERTEX, data=mesh))
                pass_.set_index_buffer(device.create_buffer(BufferUsage.INDEX, data=INDICES))
                pass_.draw_indexed(6)
        device.submit(frame)
        picture = device.read_texture(color)
        assert tuple(picture[4, 1]) == (255, 0, 0, 255)
        assert tuple(picture[4, 6]) == (0, 255, 0, 255)


class TestComputeAndCopies:
    def test_a_compute_pass_writes_a_storage_texture_that_is_read_back(self, device):
        pipeline = device.create_compute_pipeline(ComputePipelineDescription(
            program=SourceProgram(ProgramDescription((ShaderStageSource(ShaderStage.COMPUTE, NUMBER),))),
            bind_groups=((BindingLayout(0, BindingKind.STORAGE_TEXTURE, ShaderStages.COMPUTE),),)))
        picture = device.create_texture(13, 11, TextureFormat.RGBA8_UNORM,
                                        TextureUsage.STORAGE | TextureUsage.SAMPLED | TextureUsage.COPY_SRC)
        group = device.create_bind_group(pipeline, 0, [TextureBinding(0, picture)])
        frame = device.begin_frame()
        with frame.compute_pass() as pass_:
            pass_.set_pipeline(pipeline)
            pass_.set_bind_group(0, group)
            pass_.dispatch(2, 2)
        device.submit(frame)
        found = device.read_texture(picture)
        assert np.array_equal(found[..., 0], np.tile(np.arange(13), (11, 1)))
        assert np.array_equal(found[..., 1], np.tile(np.arange(11)[:, None], (1, 13)))

    def test_a_storage_texture_binding_wants_a_texture_made_for_storage(self, device):
        pipeline = device.create_compute_pipeline(ComputePipelineDescription(
            program=SourceProgram(ProgramDescription((ShaderStageSource(ShaderStage.COMPUTE, NUMBER),))),
            bind_groups=((BindingLayout(0, BindingKind.STORAGE_TEXTURE, ShaderStages.COMPUTE),),)))
        picture = device.create_texture(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED)
        with pytest.raises(ValueError, match='STORAGE'):
            device.create_bind_group(pipeline, 0, [TextureBinding(0, picture)])

    def test_a_pass_log_gives_a_compute_pass_its_program_and_the_size_of_what_it_writes(self, device):
        log = PassLog.attach(device)
        try:
            pipeline = device.create_compute_pipeline(ComputePipelineDescription(
                program=SourceProgram(ProgramDescription((ShaderStageSource(ShaderStage.COMPUTE, NUMBER),), label='number')),
                bind_groups=((BindingLayout(0, BindingKind.STORAGE_TEXTURE, ShaderStages.COMPUTE),),)))
            picture = device.create_texture(13, 11, TextureFormat.RGBA8_UNORM, TextureUsage.STORAGE | TextureUsage.SAMPLED)
            group = device.create_bind_group(pipeline, 0, [TextureBinding(0, picture)])
            frame = device.begin_frame()
            with frame.compute_pass(writes=(picture,)) as pass_:
                pass_.set_pipeline(pipeline)
                pass_.set_bind_group(0, group)
                pass_.dispatch(2, 2)
            device.submit(frame)
        finally:
            log.detach()
        [record] = log.last_frame()
        assert (record.kind, record.name, record.size, record.format) == ('compute', 'number:main', (13, 11), 'rgba8unorm')

    def test_a_compute_pass_writes_a_storage_buffer_that_is_copied(self, device):
        pipeline = device.create_compute_pipeline(ComputePipelineDescription(
            program=SourceProgram(ProgramDescription((ShaderStageSource(ShaderStage.COMPUTE, DOUBLE),))),
            bind_groups=((BindingLayout(0, BindingKind.STORAGE_READ_WRITE, ShaderStages.COMPUTE),),)))
        values = device.create_buffer(BufferUsage.STORAGE, data=np.arange(4, dtype=np.uint32))
        copied = device.create_buffer(BufferUsage.COPY_DST, 16)
        group = device.create_bind_group(pipeline, 0, [BufferBinding(0, values)])
        frame = device.begin_frame()
        with frame.compute_pass() as pass_:
            pass_.set_pipeline(pipeline)
            pass_.set_bind_group(0, group)
            pass_.dispatch(1)
        frame.copy_buffer(values, copied, 16)
        device.submit(frame)
        assert list(np.frombuffer(copied.read(16), np.uint32)) == [0, 2, 4, 6]

    def test_what_a_frame_names_many_times_is_held_once(self, device):
        values = device.create_buffer(BufferUsage.STORAGE, data=np.arange(4, dtype=np.uint32))
        copied = device.create_buffer(BufferUsage.COPY_DST, 16)
        frame = device.begin_frame()
        for _ in range(20):
            frame.copy_buffer(values, copied, 16)
        assert sorted(map(id, frame.kept)) == sorted(map(id, (values, copied)))
        number = device.timeline.next_number
        device.submit(frame)
        assert values.used == copied.used == number
        assert list(np.frombuffer(copied.read(16), np.uint32)) == [0, 1, 2, 3]

    def test_texels_are_read_back_with_a_frame(self, device):
        color = device.create_texture(4, 4, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER | TextureUsage.COPY_SRC)
        other = device.create_texture(4, 4, TextureFormat.RGBA8_UNORM, TextureUsage.COPY_DST | TextureUsage.COPY_SRC)
        frame = device.begin_frame()
        with frame.render_pass(color, clear=(0.0, 1.0, 0.0, 1.0)):
            pass
        frame.copy_texture(color, other, 2, 2, destination_origin=(2, 2))
        readback = frame.read_texels([(other, [(3, 3)])])
        device.submit(frame)
        device.wait_idle()
        assert readback.ready()
        [found] = readback.result()
        assert list(found[0]) == [0, 255, 0, 255]

    def test_a_float_texture_reads_as_float32(self, device):
        texture = device.create_texture(2, 1, TextureFormat.RGBA16_FLOAT, TextureUsage.SAMPLED | TextureUsage.COPY_DST)
        texture.write(np.array([[[0.5, 2.0, -1.0, 1.0], [0.0, 0.25, 4.0, 1.0]]], np.float32))
        found = device.read_texture(texture)
        assert found.dtype == np.float32
        assert list(found[0, 0]) == [0.5, 2.0, -1.0, 1.0]


class TestRefusals:
    def test_texels_that_do_not_fit(self, device):
        texture = device.create_texture(2, 2, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED)
        with pytest.raises(ValueError, match='goes past the 2x2 texture'):
            texture.write(np.zeros((3, 3, 4), np.uint8))

    def test_a_bind_group_missing_a_slot(self, device):
        pipeline = pipeline_of(device, SAMPLED, GROUPS)
        with pytest.raises(ValueError, match='takes the slots'):
            device.create_bind_group(pipeline, 1, [])

    def test_a_shader_that_does_not_compile(self, device):
        with pytest.raises(ValueError, match='does not compile'):
            pipeline_of(device, '#version 450\nnot GLSL')

    def test_a_closed_device(self):
        required()
        made = VulkanDevice.create()
        made.close()
        made.close()
        with pytest.raises(DeviceClosed):
            made.create_buffer(BufferUsage.VERTEX, 16)

    def test_a_device_without_ray_tracing_makes_valid_descriptor_pools(self):
        required_compiler()
        required_software()
        made = VulkanDevice.create(prefer='software', validation=True, ray_tracing=False)
        try:
            assert not made.ray_queries
            pipeline = pipeline_of(made)
            tint(made, pipeline)
            assert not made.messages
        finally:
            made.close()

    @pytest.mark.parametrize('held', ['buffer', 'readback', 'timer', 'occlusion'])
    def test_what_is_held_across_a_close_raises_instead_of_reading_freed_memory(self, held):
        required_software()
        made = VulkanDevice.create(prefer='software')
        buffer = made.create_buffer(BufferUsage.COPY_SRC, 16, data=np.arange(4, dtype=np.uint32))
        color = made.create_texture(4, 4, TextureFormat.R32_UINT, TextureUsage.RENDER | TextureUsage.COPY_SRC)
        timer, queries = made.create_timer(), made.create_occlusion_queries(2)
        frame = made.begin_frame()
        readback = frame.read_texels([(color, [(0, 0)])])
        if timer is not None:
            frame.stamp(timer, 0)
            frame.stamp(timer, 1)
            frame.resolve(timer)
        frame.reset_occlusion(queries)
        with frame.render_pass(color):
            pass
        frame.resolve_occlusion(queries, 0)
        made.submit(frame)
        made.close()
        calls = {'buffer': lambda: buffer.read(16), 'readback': readback.result,
                 'timer': (timer.wait if timer is not None else queries.wait), 'occlusion': queries.poll}
        with pytest.raises(DeviceClosed):
            calls[held]()

    def test_a_destruction_that_fails_leaves_the_others_of_its_submission_to_run(self):
        required_software()
        made = VulkanDevice.create(prefer='software')
        try:
            ran = []

            def refuses():
                ran.append('refuses')
                raise RuntimeError('refused')

            made.submit(made.begin_frame())
            made.timeline._pending[-1].retired.extend([refuses, lambda: ran.append('after')])
            with pytest.raises(RuntimeError, match='refused'):
                made.timeline.wait_all()
            assert ran == ['refuses', 'after']
            made.timeline.wait_all()
        finally:
            made.close()

    @pytest.mark.parametrize('how', ['collected', 'abandoned'])
    def test_a_frame_that_is_not_submitted_frees_its_timer_and_its_commands(self, how):
        required_compiler()
        required_software()
        made = VulkanDevice.create(prefer='software', validation=True, audit='on')
        try:
            timer = made.create_timer()
            if timer is None:
                pytest.skip('no timestamp queries')
            color = made.create_texture(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER)
            frame = made.begin_frame()
            commands = frame.commands
            frame.stamp(timer, 0)
            with frame.render_pass(color):
                pass
            frame.stamp(timer, 1)
            frame.resolve(timer, 'lost')
            assert not timer.idle and int(commands) in made.audit._recording
            if how == 'abandoned':
                frame.abandon()
            del frame
            gc.collect()
            made.begin_frame().abandon()
            assert timer.idle
            assert int(commands) not in made.audit._recording
            later = made.begin_frame()
            later.stamp(timer, 0)
            with later.render_pass(color):
                pass
            later.stamp(timer, 1)
            later.resolve(timer, 'kept')
            made.submit(later)
            timer.wait()
            assert timer.tag == 'kept'
            assert not made.messages and not made.audit.violations
        finally:
            made.close()

    def test_an_adapter_that_is_not_there(self):
        class Properties:
            deviceType, deviceName = 1, b'A GPU'

        with pytest.raises(DeviceUnavailable, match='A GPU'):
            choose_adapter([(object(), Properties())], 'nonesuch')


class TestWhichAdapterIsTaken:
    """With nothing asked, a discrete GPU is taken before an integrated one, and either before a CPU rasteriser."""

    @staticmethod
    def adapter(kind, name):
        class Properties:
            deviceType, deviceName = kind, name

        return (name, Properties())

    def test_a_discrete_gpu_before_an_integrated_one_whatever_the_enumeration_order(self, monkeypatch):
        monkeypatch.delenv(vulkan_adapters.ADAPTER_VARIABLE, raising=False)
        monkeypatch.delenv('LIBGL_ALWAYS_SOFTWARE', raising=False)
        integrated = self.adapter(1, b'Intel(R) UHD Graphics 630')
        discrete = self.adapter(2, b'NVIDIA GeForce GTX 1650')
        assert choose_adapter([integrated, discrete])[0] == discrete[0]
        assert choose_adapter([discrete, integrated])[0] == discrete[0]

    def test_an_integrated_gpu_before_a_cpu_rasteriser(self, monkeypatch):
        monkeypatch.delenv(vulkan_adapters.ADAPTER_VARIABLE, raising=False)
        monkeypatch.delenv('LIBGL_ALWAYS_SOFTWARE', raising=False)
        cpu = self.adapter(4, b'llvmpipe')
        integrated = self.adapter(1, b'AMD Radeon Graphics')
        assert choose_adapter([cpu, integrated])[0] == integrated[0]

    def test_devices_of_one_kind_keep_the_order_the_driver_listed_them_in(self, monkeypatch):
        monkeypatch.delenv(vulkan_adapters.ADAPTER_VARIABLE, raising=False)
        monkeypatch.delenv('LIBGL_ALWAYS_SOFTWARE', raising=False)
        first = self.adapter(2, b'GPU one')
        second = self.adapter(2, b'GPU two')
        assert choose_adapter([first, second])[0] == first[0]

    def test_a_name_still_takes_the_integrated_gpu(self, monkeypatch):
        monkeypatch.delenv(vulkan_adapters.ADAPTER_VARIABLE, raising=False)
        integrated = self.adapter(1, b'Intel(R) UHD Graphics 630')
        discrete = self.adapter(2, b'NVIDIA GeForce GTX 1650')
        assert choose_adapter([discrete, integrated], 'intel')[0] == integrated[0]


class TestAFenceThatNeverSignals:
    def test_the_device_is_lost_and_the_wait_raises(self, monkeypatch):
        required()
        made = VulkanDevice.create(ray_tracing=False)
        try:
            color = made.create_texture(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER)
            frame = made.begin_frame()
            with frame.render_pass(color):
                pass
            made.submit(frame)
            monkeypatch.setattr(vulkan_device.vk, 'vkWaitForFences', lambda *args: vulkan_device.vk.VK_TIMEOUT)
            with pytest.raises(vulkan_device.vk.VkError):
                made.timeline.wait_for(made.timeline.submitted)
            assert made.lost is not None and 'did not finish' in made.lost
            with pytest.raises(DeviceClosed):
                made.alive()
        finally:
            monkeypatch.undo()
            made.close()


class TestHowLongAWaitLasts:
    """A CPU rasteriser compiles a pipeline's shader variants in the submission that first draws with it, which on two loaded cores
    takes over 30 seconds for the ray traced lit shader."""

    @pytest.mark.parametrize('software, seconds', [(False, 30), (True, 120)])
    def test_the_kind_of_device_sets_the_limit_of_each_wait(self, monkeypatch, software, seconds):
        required_software()
        made = VulkanDevice.create('software', ray_tracing=False)
        try:
            made.software = software
            made.timeline = submission.Timeline(made)
            color = made.create_texture(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER)
            frame = made.begin_frame()
            with frame.render_pass(color):
                pass
            made.submit(frame)
            limits = []
            real = vulkan_device.vk.vkWaitForFences

            def waited(device, count, fences, every, limit):
                limits.append(limit)
                return real(device, count, fences, every, limit)

            with monkeypatch.context() as patch:
                patch.setattr(vulkan_device.vk, 'vkWaitForFences', waited)
                made.timeline.wait_for(made.timeline.submitted)
            assert limits == [seconds * 10 ** 9]
        finally:
            made.close()


#: Occupies the queue for about a second on the CPU rasteriser: 256 groups of 64 invocations, each looping.
BUSY = '''
import numpy as np
from OpenGLContext.backends.vulkan.device import VulkanDevice
from OpenGLContext.render.device import (
    BindingKind, BindingLayout, BufferBinding, BufferUsage, ComputePipelineDescription, ProgramDescription, ShaderStage,
    ShaderStages, ShaderStageSource, SourceProgram)

LOOP = """#version 450
layout(local_size_x = 64) in;
layout(set = 0, binding = 0, std430) buffer Values { uint values[]; };
void main() {
    uint x = gl_GlobalInvocationID.x;
    for (uint i = 0u; i < 60000u; i++) { x = x * 1664525u + 1013904223u; }
    values[gl_GlobalInvocationID.x & 255u] = x;
}
"""
device = VulkanDevice.create('software')
pipeline = device.create_compute_pipeline(ComputePipelineDescription(
    program=SourceProgram(ProgramDescription((ShaderStageSource(ShaderStage.COMPUTE, LOOP),))),
    bind_groups=((BindingLayout(0, BindingKind.STORAGE_READ_WRITE, ShaderStages.COMPUTE),),)))
values = device.create_buffer(BufferUsage.STORAGE, data=np.zeros(256, dtype=np.uint32))
group = device.create_bind_group(pipeline, 0, [BufferBinding(0, values)])
frame = device.begin_frame()
with frame.compute_pass() as pass_:
    pass_.set_pipeline(pipeline)
    pass_.set_bind_group(0, group)
    pass_.dispatch(256)
device.submit(frame)
device.note_lost('submission 1 did not finish in 30 s')
device.close()
print('closed', device.leaked)
'''


class TestADeviceThatFailsPartWayThroughItsMaking:
    """What was made is destroyed, in order, and nothing is left to run at exit."""

    #: The calls that make and destroy what a device owns, in the order they are expected to be destroyed.
    DESTROYERS = ('vkDestroyCommandPool', 'vkDestroyPipelineCache', 'vkDestroyDevice', 'vkDestroyInstance')

    @pytest.fixture
    def making(self, monkeypatch):
        """``(calls made, exit hooks registered)`` of a device made while these are watched."""
        required_software()
        calls, hooks = [], []

        def noting(name):
            real = getattr(vulkan_device.vk, name)

            def made(*arguments):
                calls.append(name)
                return real(*arguments)

            return made

        for name in ('vkCreateDevice', *self.DESTROYERS):
            monkeypatch.setattr(vulkan_device.vk, name, noting(name))
        monkeypatch.setattr(vulkan_device.processexit, 'at_exit', hooks.append)
        return calls, hooks

    def test_a_misspelt_quirk_is_refused_before_the_device_is_made(self, making, monkeypatch):
        calls, hooks = making
        monkeypatch.setenv(vulkan_device.driver_quirks.QUIRKS_VARIABLE, 'nonesuch')
        with pytest.raises(ValueError, match='nonesuch'):
            VulkanDevice.create('software')
        assert calls == ['vkDestroyInstance']
        assert not hooks

    @pytest.mark.parametrize('failing, destroyed', [
        ('vkCreatePipelineCache', DESTROYERS[2:]),
        ('vkCreateCommandPool', DESTROYERS[1:]),
    ])
    def test_a_failure_after_the_device_destroys_what_was_made(self, making, monkeypatch, failing, destroyed):
        calls, hooks = making

        def fail(*arguments):
            raise RuntimeError('a stand-in failure')

        monkeypatch.setattr(vulkan_device.vk, failing, fail)
        with pytest.raises(RuntimeError, match='stand-in'):
            VulkanDevice.create('software')
        assert calls == ['vkCreateDevice', *destroyed]
        assert not hooks

    def test_a_failure_of_the_last_thing_made_destroys_all_before_it(self, making, monkeypatch):
        calls, hooks = making

        def fail(*arguments):
            raise RuntimeError('a stand-in failure')

        monkeypatch.setattr(vulkan_device.recorders, 'KeptPasses', fail)
        with pytest.raises(RuntimeError, match='stand-in'):
            VulkanDevice.create('software')
        assert calls == ['vkCreateDevice', *self.DESTROYERS]
        assert not hooks


def refused(name, code):
    """A stand-in for the Vulkan call ``name`` that reports the result ``code``."""
    def call(*arguments):
        raise vulkan_device.vk.error_class(code)(code, name)

    return call


class TestErrorPaths:
    @pytest.mark.parametrize('kind, destroyer', [('buffer', 'vkDestroyBuffer'), ('texture', 'vkDestroyImage')])
    @pytest.mark.parametrize('failing', ['reserve', 'bind'])
    def test_a_resource_with_no_memory_leaves_no_handle(self, monkeypatch, kind, destroyer, failing):
        required_software()
        made = VulkanDevice.create('software', ray_tracing=False)
        try:
            # A block of each kind is allocated before the calls are counted.
            made.create_buffer(BufferUsage.UNIFORM, 16)
            made.create_texture(4, 4, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED)
            destroyed, released = [], []
            real = getattr(vulkan_device.vk, destroyer)
            monkeypatch.setattr(vulkan_device.vk, destroyer, lambda *args: destroyed.append(args) or real(*args))
            release = made.memory.release
            monkeypatch.setattr(made.memory, 'release', lambda place: released.append(place) or release(place))
            code = vulkan_device.vk.VK_ERROR_OUT_OF_DEVICE_MEMORY
            if failing == 'reserve':
                monkeypatch.setattr(made, 'reserve', refused('vkAllocateMemory', code))
            else:
                name = 'vkBindBufferMemory' if kind == 'buffer' else 'vkBindImageMemory'
                monkeypatch.setattr(vulkan_device.vk, name, refused(name, code))
            with pytest.raises(vulkan_device.vk.VkErrorOutOfDeviceMemory):
                if kind == 'buffer':
                    made.create_buffer(BufferUsage.UNIFORM, 16)
                else:
                    made.create_texture(4, 4, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED)
            assert len(destroyed) == 1
            assert len(released) == (failing == 'bind')
        finally:
            monkeypatch.undo()
            made.close()

    @pytest.mark.parametrize('name', ['vkEnumeratePhysicalDevices', 'vkEnumerateDeviceExtensionProperties', 'vkCreateDevice'])
    def test_a_driver_that_refuses_a_device_says_it_is_unavailable(self, monkeypatch, name):
        required_software()
        monkeypatch.setattr(vulkan_device.vk, name, refused(name, vulkan_device.vk.VK_ERROR_INITIALIZATION_FAILED))
        with pytest.raises(DeviceUnavailable, match=name):
            VulkanDevice.create('software')

    def test_adapters_that_cannot_be_listed_say_the_api_is_unavailable(self, monkeypatch):
        required_software()
        monkeypatch.setattr(vulkan_device.vk, 'vkEnumeratePhysicalDevices',
                            refused('vkEnumeratePhysicalDevices', vulkan_device.vk.VK_ERROR_INITIALIZATION_FAILED))
        with pytest.raises(DeviceUnavailable, match='vkEnumeratePhysicalDevices'):
            vulkan_adapters.available_adapters()

    def test_commands_whose_recording_raises_are_freed(self, monkeypatch):
        required_software()
        made = VulkanDevice.create('software', ray_tracing=False, audit='on')
        try:
            freed = []
            real = vulkan_device.vk.vkFreeCommandBuffers
            monkeypatch.setattr(vulkan_device.vk, 'vkFreeCommandBuffers', lambda *args: freed.append(args[3]) or real(*args))
            with pytest.raises(KeyError):
                with made.immediate() as commands:
                    raise KeyError('the body of the block')
            assert [int(each) for [each] in freed] == [int(commands)]
            assert int(commands) not in made.audit._recording
        finally:
            monkeypatch.undo()
            made.close()


class TestClosingADeviceNotedLost:
    """A wait that ran out notes the device lost though its queue may only be slow, and the driver faults on the destruction of what a running submission uses."""

    @staticmethod
    def made_with_a_submission_pending():
        required_software()
        made = VulkanDevice.create('software', ray_tracing=False)
        color = made.create_texture(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER)
        frame = made.begin_frame()
        with frame.render_pass(color):
            pass
        made.submit(frame)
        return made

    def test_a_queue_still_busy_at_the_close_is_waited_for(self):
        reason = software_unavailable('vulkan') or glsl_compiler_unavailable()
        if reason:
            pytest.skip(reason)
        run = subprocess.run([sys.executable, '-X', 'faulthandler', '-c', BUSY], capture_output=True, text=True, timeout=300,
                             check=False, env={**os.environ, vulkan_adapters.ADAPTER_VARIABLE: 'software'})
        assert run.returncode == 0, (run.returncode, run.stderr[-1500:])
        assert run.stdout.split() == ['closed', 'False']

    def test_a_submission_that_does_not_finish_leaves_the_device_undestroyed(self, monkeypatch):
        made = self.made_with_a_submission_pending()
        made.note_lost('submission 1 did not finish in 30 s')
        destroyed = []
        with monkeypatch.context() as patch:
            patch.setattr(made.timeline, 'limit', 10 ** 7)
            patch.setattr(vulkan_device.vk, 'vkWaitForFences', lambda *args: vulkan_device.vk.VK_TIMEOUT)
            patch.setattr(vulkan_device.vk, 'vkDestroyDevice', destroyed.append)
            made.close()
            made.close()
        assert made.leaked
        assert made.closing
        assert not destroyed
        # What the leak left is closed for the run's sake, as a wait that finished would have.
        made._closed = made._leaked = False
        made.close()
        assert not made.leaked

    def test_a_device_the_driver_reports_gone_is_destroyed(self, monkeypatch):
        made = self.made_with_a_submission_pending()
        # The driver ends the work of a device it reports gone; this one is only said to be, so its work ends here.
        vulkan_device.vk.vkDeviceWaitIdle(made.handle)
        made.note_lost('VK_ERROR_DEVICE_LOST')
        destroyed = []
        real = vulkan_device.vk.vkDestroyDevice

        def gone(*args):
            raise vulkan_device.vk.error_class(vulkan_device.vk.VK_ERROR_DEVICE_LOST)(
                vulkan_device.vk.VK_ERROR_DEVICE_LOST, 'vkWaitForFences')

        def destroy(handle):
            destroyed.append(handle)
            real(handle)

        with monkeypatch.context() as patch:
            patch.setattr(vulkan_device.vk, 'vkWaitForFences', gone)
            patch.setattr(vulkan_device.vk, 'vkDestroyDevice', destroy)
            made.close()
        assert not made.leaked
        assert len(destroyed) == 1

    def test_what_was_left_for_a_running_submission_is_destroyed_once_it_has_finished(self):
        made = self.made_with_a_submission_pending()
        made.note_lost('submission 1 did not finish in 30 s')
        destroyed = []
        made.after_settling(lambda: destroyed.append(made.closing))
        made.close()
        assert destroyed == [True]

    def test_a_loss_the_close_finds_is_noted_and_the_device_destroyed(self, monkeypatch):
        made = self.made_with_a_submission_pending()
        vulkan_device.vk.vkDeviceWaitIdle(made.handle)

        def gone(*arguments):
            raise vulkan_device.vk.error_class(vulkan_device.vk.VK_ERROR_DEVICE_LOST)(
                vulkan_device.vk.VK_ERROR_DEVICE_LOST, 'vkDeviceWaitIdle')

        with monkeypatch.context() as patch:
            patch.setattr(vulkan_device.vk, 'vkDeviceWaitIdle', gone)
            made.close()
        assert made.lost
        assert not made.leaked

    @pytest.mark.parametrize('kind', ['timer', 'occlusion'])
    def test_a_loss_a_query_read_finds_is_noted(self, monkeypatch, kind):
        required_software()
        made = VulkanDevice.create('software', ray_tracing=False)
        try:
            def gone(*arguments):
                raise vulkan_device.vk.error_class(vulkan_device.vk.VK_ERROR_DEVICE_LOST)(
                    vulkan_device.vk.VK_ERROR_DEVICE_LOST, 'vkGetQueryPoolResults')

            if kind == 'timer':
                queries = made.create_timer()
                if queries is None:
                    pytest.skip('no timestamp queries')
            else:
                queries = made.create_occlusion_queries(2)
                queries._used = 1
            monkeypatch.setattr(vulkan_device.vk, 'vkGetQueryPoolResults', gone)
            with pytest.raises(vulkan_device.vk.VkErrorDeviceLost):
                queries._collect()
            assert made.lost
        finally:
            monkeypatch.undo()
            made.close()

    def test_a_submission_that_was_only_slow_is_waited_for_and_the_device_destroyed(self):
        made = self.made_with_a_submission_pending()
        made.note_lost('submission 1 did not finish in 30 s')
        made.close()
        assert not made.leaked
        assert made.closing


WGSL = """
override LEVEL: u32 = 1u;
struct Frame { tint: vec4<f32> }
@group(0) @binding(0) var<uniform> frame: Frame;
struct Varying { @builtin(position) position: vec4<f32>, @location(0) shade: vec4<f32> }
@vertex fn place(@location(0) position: vec3<f32>, @location(1) colour: vec4<f32>) -> Varying {
    return Varying(vec4<f32>(position, 1.0), colour);
}
@fragment fn paint(found: Varying) -> @location(0) vec4<f32> {
    return found.shade * frame.tint * vec4<f32>(f32(LEVEL), 1.0, 1.0, 1.0);
}
"""

DEPTH_READER = """
@group(0) @binding(0) var depths: texture_depth_2d;
@vertex fn place(@location(0) position: vec3<f32>) -> @builtin(position) vec4<f32> {
    return vec4<f32>(position, 1.0);
}
@fragment fn paint(@builtin(position) at: vec4<f32>) -> @location(0) vec4<f32> {
    let found = textureLoad(depths, vec2<i32>(at.xy), 0);
    return vec4<f32>(found, 0.0, 0.0, 1.0);
}
"""

LEVEL_READER = """
@group(0) @binding(0) var above: texture_2d<f32>;
@vertex fn place(@location(0) position: vec3<f32>) -> @builtin(position) vec4<f32> {
    return vec4<f32>(position, 1.0);
}
@fragment fn paint() -> @location(0) vec4<f32> {
    return textureLoad(above, vec2<i32>(0, 0), 0);
}
"""

CUBES = """
@group(0) @binding(0) var skies: texture_cube_array<f32>;
@group(0) @binding(1) var filtering: sampler;
@vertex fn place(@location(0) position: vec3<f32>) -> @builtin(position) vec4<f32> {
    return vec4<f32>(position, 1.0);
}
@fragment fn paint() -> @location(0) vec4<f32> {
    return textureSampleLevel(skies, filtering, vec3<f32>(1.0, 0.0, 0.0), 0, 0.0);
}
"""


@pytest.fixture(scope='module')
def translating():
    """A validating device for WGSL programs."""
    if not translator_found():
        pytest.skip('no WGSL to SPIR-V translator (naga)')
    required()
    device = VulkanDevice.create(validation=True)
    yield device
    device.close()
    assert not device.messages


@pytest.fixture
def wgsl(translating):
    before = len(translating.messages)
    yield translating
    assert not translating.messages[before:], 'the validation layer reported errors'


def wgsl_pipeline(device, source, groups, layout=LAYOUT, **named):
    named.setdefault('color_formats', (TextureFormat.RGBA8_UNORM,))
    return device.create_pipeline(PipelineDescription(
        program=SourceProgram.of(source, vertex='place', fragment='paint'),
        vertex_layouts=(layout,), bind_groups=groups, **named))


def full_screen(device, pass_):
    pass_.set_vertex_buffer(0, device.create_buffer(BufferUsage.VERTEX, data=quad(0.5, (1, 1, 1, 1))))
    pass_.set_index_buffer(device.create_buffer(BufferUsage.INDEX, data=INDICES))
    pass_.draw_indexed(6)


UNIFORM_GROUP = ((BindingLayout(0, BindingKind.UNIFORM, ShaderStages.GRAPHICS),),)
POSITIONS = VertexLayout(stride=36, attributes=(VertexAttribute(VertexFormat.FLOAT32X3, 0, 0),))


class TestWGSL:
    """WGSL programs, the language the engine's raster passes are written in."""

    @pytest.mark.parametrize('constants,red', [({}, 128), ({'LEVEL': 0}, 0)])
    def test_a_wgsl_program_draws_with_its_constants(self, wgsl, constants, red):
        pipeline = wgsl_pipeline(wgsl, WGSL, UNIFORM_GROUP, LAYOUT_NO_UV, constants=constants)
        group = tint(wgsl, pipeline, (0.5, 1, 1, 1))
        color = wgsl.create_texture(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER)
        frame = wgsl.begin_frame()
        with frame.render_pass(color) as pass_:
            pass_.set_pipeline(pipeline)
            pass_.set_bind_group(0, group)
            full_screen(wgsl, pass_)
        wgsl.submit(frame)
        found = wgsl.read_texture(color)[4, 4]
        assert abs(int(found[0]) - red) <= 1 and list(found[1:]) == [255, 255, 255]

    def test_a_bind_group_set_before_its_pipeline(self, wgsl):
        pipeline = wgsl_pipeline(wgsl, WGSL, UNIFORM_GROUP, LAYOUT_NO_UV)
        group = tint(wgsl, pipeline, (0, 1, 0, 1))
        color = wgsl.create_texture(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER)
        frame = wgsl.begin_frame()
        with frame.render_pass(color) as pass_:
            pass_.set_bind_group(0, group)
            pass_.set_pipeline(pipeline)
            full_screen(wgsl, pass_)
        wgsl.submit(frame)
        assert list(wgsl.read_texture(color)[4, 4]) == [0, 255, 0, 255]

    def test_a_source_that_does_not_translate(self, wgsl):
        with pytest.raises(ValueError, match='does not translate'):
            wgsl_pipeline(wgsl, 'fn place( {', UNIFORM_GROUP, LAYOUT_NO_UV)


class TestWhatTheRasterPassesNeed:
    def test_a_depth_texture_read_while_it_is_tested_read_only(self, wgsl):
        depth = wgsl.create_texture(8, 8, TextureFormat.DEPTH32_FLOAT, TextureUsage.RENDER | TextureUsage.SAMPLED)
        color = wgsl.create_texture(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER)
        groups = ((BindingLayout(0, BindingKind.DEPTH_TEXTURE, ShaderStages.FRAGMENT),),)
        pipeline = wgsl_pipeline(
            wgsl, DEPTH_READER, groups, POSITIONS, depth_format=TextureFormat.DEPTH32_FLOAT,
            depth=DepthState(write=False, compare=CompareFunction.ALWAYS))
        group = wgsl.create_bind_group(pipeline, 0, [TextureBinding(0, depth)])
        frame = wgsl.begin_frame()
        with frame.render_pass(None, depth, depth_clear=0.5):
            pass
        with frame.render_pass(color, depth, depth_read_only=True) as pass_:
            pass_.set_pipeline(pipeline)
            pass_.set_bind_group(0, group)
            full_screen(wgsl, pass_)
        wgsl.submit(frame)
        assert abs(int(wgsl.read_texture(color)[4, 4, 0]) - 128) <= 1

    def test_a_mip_level_drawn_from_the_level_above_it(self, wgsl):
        chain = wgsl.create_texture(8, 8, TextureFormat.RGBA8_UNORM,
                                    TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_DST, mip_levels=2)
        chain.write(np.full((8, 8, 4), 200, np.uint8))
        groups = ((BindingLayout(0, BindingKind.TEXTURE, ShaderStages.FRAGMENT),),)
        pipeline = wgsl_pipeline(wgsl, LEVEL_READER, groups, POSITIONS)
        group = wgsl.create_bind_group(pipeline, 0, [TextureBinding(0, chain, levels=(0, 1))])
        frame = wgsl.begin_frame()
        with frame.render_pass(chain, color_level=1) as pass_:
            pass_.set_pipeline(pipeline)
            pass_.set_bind_group(0, group)
            full_screen(wgsl, pass_)
        wgsl.submit(frame)
        assert list(wgsl.read_texture(chain, level=1)[2, 2]) == [200, 200, 200, 200]

    def test_one_cube_bound_as_an_array_of_cubes(self, wgsl):
        cube = wgsl.create_texture(2, 2, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED | TextureUsage.COPY_DST,
                                   layers=6, cube=True)
        for face in range(6):
            cube.write(np.full((2, 2, 4), 40 * face, np.uint8), layer=face)
        groups = ((BindingLayout(0, BindingKind.TEXTURE_CUBE_ARRAY, ShaderStages.FRAGMENT),
                   BindingLayout(1, BindingKind.SAMPLER, ShaderStages.FRAGMENT)),)
        pipeline = wgsl_pipeline(wgsl, CUBES, groups, POSITIONS)
        group = wgsl.create_bind_group(
            pipeline, 0, [TextureBinding(0, cube), SamplerBinding(1, wgsl.create_sampler('nearest', 'clamp'))])
        color = wgsl.create_texture(4, 4, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER)
        frame = wgsl.begin_frame()
        with frame.render_pass(color) as pass_:
            pass_.set_pipeline(pipeline)
            pass_.set_bind_group(0, group)
            full_screen(wgsl, pass_)
        wgsl.submit(frame)
        assert list(wgsl.read_texture(color)[2, 2]) == [0, 0, 0, 0]

    def test_an_integer_target_is_cleared_to_a_whole_number(self, device):
        ids = device.create_texture(2, 2, TextureFormat.R32_UINT, TextureUsage.RENDER | TextureUsage.COPY_SRC)
        frame = device.begin_frame()
        with frame.render_pass(ids, clear=(7.0, 0.0, 0.0, 0.0)):
            pass
        device.submit(frame)
        assert (device.read_texture(ids) == 7).all()

    def test_a_timer_measures_a_frame(self, device):
        timer = device.create_timer()
        if timer is None:
            pytest.skip('%s has no timestamp queries' % (device.description,))
        color = device.create_texture(64, 64, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER)
        assert timer.idle and timer.milliseconds is None
        frame = device.begin_frame()
        frame.stamp(timer, 0)
        with frame.render_pass(color):
            pass
        frame.stamp(timer, 1)
        frame.resolve(timer, 'first')
        assert not timer.idle
        device.submit(frame)
        timer.wait()
        assert timer.idle and timer.reading == 1 and timer.tag == 'first'
        assert 0.0 <= timer.milliseconds < 1000.0


class TestFormats:
    @pytest.mark.parametrize('format', list(TextureFormat), ids=lambda format: format.value)
    def test_each_texture_format_is_made_and_written_under_validation_or_refused(self, device, format):
        if format.is_depth:
            try:
                texture = device.create_texture(4, 4, format, TextureUsage.RENDER | TextureUsage.SAMPLED)
            except DeviceUnavailable as refused:
                assert format.value in str(refused)
                return
            assert texture.format is format
            return
        usage = TextureUsage.SAMPLED | TextureUsage.COPY_DST | TextureUsage.COPY_SRC | TextureUsage.RENDER
        if format in (TextureFormat.RGB8_UNORM, TextureFormat.RGB16_FLOAT):
            with pytest.raises(DeviceUnavailable, match=format.value):
                device.create_texture(4, 4, format, usage)
            return
        kind, channels = vulkan_formats.texel_layout(format)
        texture = device.create_texture(3, 2, format, usage)
        texels = np.zeros((2, 3, channels), kind)
        texture.write(texels)
        assert device.read_texture(texture).shape == (2, 3, channels)


def blocks(width, height, layer=0):
    """A picture of two-texel squares, each of one level of grey."""
    row = np.arange(width // 2).repeat(2)[:width]
    column = np.arange(height // 2).repeat(2)[:height]
    grey = (40 * layer + 10 * row[None, :] + 30 * column[:, None]).astype(np.uint8)
    return np.stack([grey, grey, grey, np.full_like(grey, 255)], axis=2)


def test_a_new_buffer_holds_its_data_and_zeros_after_it(device):
    made = device.create_buffer(BufferUsage.COPY_SRC, 32, data=np.arange(1, 4, dtype=np.uint32))
    assert list(np.frombuffer(made.read(32), np.uint32)) == [1, 2, 3, 0, 0, 0, 0, 0]


def test_an_enlarged_buffer_begins_with_what_the_buffer_held(device):
    held = device.create_buffer(BufferUsage.STORAGE | BufferUsage.COPY_SRC, 16, data=np.arange(1, 5, dtype=np.uint32))
    held.write(np.array([9], np.uint32), 4)
    made = device.enlarge_buffer(held, 64)
    assert made.size == 64
    assert list(np.frombuffer(made.read(16), np.uint32)) == [1, 9, 3, 4]
    with pytest.raises(ValueError):
        device.enlarge_buffer(made, 32)


class TestMipLevelsMadeOnTheDevice:
    def made(self, device, pictures, **kind):
        height, width = pictures[0].shape[:2]
        texture = device.create_texture(
            width, height, TextureFormat.RGBA8_UNORM,
            TextureUsage.SAMPLED | TextureUsage.COPY_DST | TextureUsage.COPY_SRC,
            mip_levels=max(width, height).bit_length(), **kind)
        for layer, picture in enumerate(pictures):
            texture.write(picture, layer=layer)
        device.generate_mipmaps(texture)
        return texture

    def test_each_level_averages_the_one_above(self, device):
        assert device.generates_mipmaps
        picture = blocks(8, 4)
        texture = self.made(device, [picture])
        assert np.array_equal(device.read_texture(texture, level=1), picture[::2, ::2])
        last = device.read_texture(texture, level=3)
        assert last.shape == (1, 1, 4)
        assert abs(int(last[0, 0, 0]) - picture[..., 0].mean()) <= 1

    def test_every_layer_of_an_array_has_its_own_levels(self, device):
        pictures = [blocks(4, 4, layer) for layer in range(3)]
        texture = self.made(device, pictures, layers=3)
        for layer, picture in enumerate(pictures):
            assert np.array_equal(device.read_texture(texture, level=1, layer=layer), picture[::2, ::2])

    def test_a_picture_of_odd_sides_is_filtered_down_to_one_texel(self, device):
        texture = self.made(device, [np.full((3, 5, 4), 90, np.uint8)])
        assert list(device.read_texture(texture, level=2)[0, 0]) == [90, 90, 90, 90]

    def test_a_3d_texture_is_refused(self, device):
        volume = device.create_texture(4, 4, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED | TextureUsage.COPY_DST, depth=4)
        with pytest.raises(ValueError, match='3D'):
            device.generate_mipmaps(volume)

    def test_the_levels_made_in_a_frame_are_those_a_draw_a_level_makes(self, device):
        """The glass's backdrop both ways, of odd sides on the way down, where a level's texel lies between texels of the level above."""
        from OpenGLContext.passes.webgpuglass import Backdrop
        texels = np.random.default_rng(3).random((37, 61, 4)).astype(np.float16)
        texels[..., 3] = 1.0
        scene = device.create_texture(61, 37, TextureFormat.RGBA16_FLOAT, TextureUsage.SAMPLED | TextureUsage.COPY_DST)
        scene.write(texels)
        found = []
        for generates in (True, False):
            made = Backdrop(device, 61, 37, TextureFormat.RGBA16_FLOAT)
            assert made.generates
            made.generates = generates
            frame = FrameList(device.begin_frame())
            made.record(frame, scene)
            assert len(frame.steps) == (2 if generates else 6)
            assert frame.lives()[made.texture] == (0, len(frame.steps) - 1)
            frame.play()
            device.submit(frame.frame)
            found.append([device.read_texture(made.texture, level=level) for level in range(made.texture.mip_levels)])
        for blitted, drawn in zip(*found, strict=True):
            np.testing.assert_allclose(blitted, drawn, atol=0.006)


class TestTheContractTheWebGPUDeviceKeeps:
    """What the raster pass and its tests rely on of any device."""

    @pytest.mark.parametrize('format', [TextureFormat.RGBA8_UNORM, TextureFormat.RGBA16_FLOAT,
                                        TextureFormat.DEPTH32_FLOAT, TextureFormat.R32_UINT])
    def test_a_new_texture_reads_as_zero(self, device, format):
        for _ in range(2):
            texture = device.create_texture(8, 8, format, TextureUsage.SAMPLED | TextureUsage.RENDER,
                                            mip_levels=2, layers=2)
            assert (device.read_texture(texture, layer=1, level=1) == 0).all()
            if not format.is_depth:
                texture.write(np.full((8, 8, device.read_texture(texture).shape[2]), 7,
                                      device.read_texture(texture).dtype))
            del texture
            device.begin_frame()

    def test_a_new_buffer_holds_zeros(self, device):
        for _ in range(2):
            buffer = device.create_buffer(BufferUsage.COPY_DST, 4096)
            assert buffer.read(4096) == bytes(4096)
            buffer.write(b'\xff' * 4096)
            del buffer
            device.submit(device.begin_frame())

    @pytest.mark.parametrize('asked,message', [
        ({'mip_levels': 4}, '4 mip levels do not fit a 4x4 texture'),
        ({'mip_levels': 2, 'depth': 4}, 'a 3D texture has one mip level and no layers'),
    ])
    def test_a_texture_that_cannot_be_made(self, device, asked, message):
        with pytest.raises(ValueError, match=message):
            device.create_texture(4, 4, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED, **asked)

    def test_levels_and_layers_past_a_texture(self, device):
        texture = device.create_texture(4, 4, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED | TextureUsage.RENDER,
                                        mip_levels=3, layers=2)
        texels = np.zeros((1, 1, 4), np.uint8)
        with pytest.raises(ValueError, match='mip level 3 is not in a texture of 3 levels'):
            texture.write(texels, level=3)
        with pytest.raises(ValueError, match='layer 2 is not in a texture of 2 layers'):
            texture.write(texels, layer=2)
        with pytest.raises(ValueError, match='past the 2x2 texture'):
            texture.write(np.zeros((4, 4, 4), np.uint8), level=1)
        with pytest.raises(ValueError, match='mip level 3 is not in a texture of 3 levels'):
            device.begin_frame().render_pass(texture, None, color_level=3).__enter__()
        pipeline = pipeline_of(device, SAMPLED, GROUPS)
        with pytest.raises(ValueError, match='mip levels 2 to 3 are not in a texture of 3 levels'):
            device.create_bind_group(pipeline, 1, [
                TextureBinding(0, texture, levels=(2, 2)), SamplerBinding(1, device.create_sampler())])

    def test_a_timer_is_free_again_after_a_submit_that_fails(self, device, monkeypatch):
        timer = device.create_timer()
        if timer is None:
            pytest.skip('%s has no timestamp queries' % (device.description,))
        frame = device.begin_frame()
        frame.stamp(timer, 0)
        frame.stamp(timer, 1)
        frame.resolve(timer)

        def refused(commands, kept=None, frame=False):
            raise RuntimeError('refused')

        monkeypatch.setattr(device.timeline, 'submit', refused)
        with pytest.raises(RuntimeError, match='refused'):
            device.submit(frame)
        assert timer.idle and timer.reading == 0

    def test_a_depth_layer_past_a_texture(self, device):
        depth = device.create_texture(4, 4, TextureFormat.DEPTH24, TextureUsage.RENDER, layers=2)
        with pytest.raises(ValueError, match='layer 2 is not in a texture of 2 layers'):
            device.begin_frame().render_pass(None, depth, depth_layer=2).__enter__()

    def test_an_index_format_named_by_its_value(self, device):
        pipeline = pipeline_of(device)
        color = device.create_texture(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER)
        depth = device.create_texture(8, 8, TextureFormat.DEPTH24, TextureUsage.RENDER)
        frame = device.begin_frame()
        with frame.render_pass(color, depth) as pass_:
            pass_.set_pipeline(pipeline)
            pass_.set_bind_group(0, tint(device, pipeline, (0, 1, 0, 1)))
            pass_.set_vertex_buffer(0, device.create_buffer(BufferUsage.VERTEX, data=quad(0.5, (1, 1, 1, 1))))
            pass_.set_index_buffer(device.create_buffer(BufferUsage.INDEX, data=INDICES), 'uint32')
            pass_.draw_indexed(6)
        device.submit(frame)
        assert list(device.read_texture(color)[4, 4]) == [0, 255, 0, 255]

    def test_a_readback_read_a_second_time(self, device):
        texture = device.create_texture(2, 2, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER)
        frame = device.begin_frame()
        readback = frame.read_texels([(texture, [(0, 0)])])
        device.submit(frame)
        readback.result()
        with pytest.raises(RuntimeError, match='read or released'):
            readback.result()


class TestMemory:
    def test_many_buffers_share_a_few_blocks_of_memory(self, device):
        before = device.memory.blocks
        buffers = [device.create_buffer(BufferUsage.UNIFORM, data=np.full(16, number, np.uint32))
                   for number in range(2000)]
        # One block holds the buffers and, on a device whose buffers are written through copies, one the staging for their data.
        assert device.memory.blocks - before <= 2
        for number, buffer in enumerate(buffers):
            assert np.frombuffer(buffer.read(64), np.uint32)[15] == number

    def test_textures_share_blocks_too(self, device):
        before = device.memory.blocks
        textures = [device.create_texture(64, 64, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED | TextureUsage.COPY_DST)
                    for _ in range(50)]
        for number, texture in enumerate(textures):
            texture.write(np.full((64, 64, 4), number, np.uint8))
        # One block holds the images and one the staging for their writes; a device that has staged before already has the second.
        assert device.memory.blocks - before <= 2
        for number, texture in enumerate(textures):
            assert device.read_texture(texture)[10, 10, 0] == number


# A tint read after work that takes the device a while, so that what the host writes next arrives before the draw runs.
SLOW = """#version 450
layout(set = 0, binding = 0) uniform Frame { vec4 tint; } frame;
layout(location = 0) in vec4 shade;
layout(location = 0) out vec4 result;
void main() {
    float spun = shade.r;
    for (int i = 0; i < 4000; ++i) spun = fract(spun * 1.0001 + 0.31);
    result = frame.tint + vec4(spun * 1e-7);
}
"""


class TestFramesInFlight:
    """``submit`` does not wait, and what the host writes after it belongs to the next frame."""

    def painted(self, device, pipeline, group, target, counted=True):
        frame = device.begin_frame()
        with frame.render_pass(target) as pass_:
            pass_.set_pipeline(pipeline)
            pass_.set_bind_group(0, group)
            pass_.set_vertex_buffer(0, device.create_buffer(BufferUsage.VERTEX, data=quad(0.5, (1, 1, 1, 1))))
            pass_.set_index_buffer(device.create_buffer(BufferUsage.INDEX, data=INDICES))
            pass_.draw_indexed(6)
        device.submit(frame, counted=counted)

    def slow(self, device):
        pipeline = device.create_pipeline(PipelineDescription(
            program=program(SLOW), vertex_layouts=(LAYOUT,), bind_groups=GROUPS[:1]))
        buffer = device.create_buffer(BufferUsage.UNIFORM, data=np.array((1, 0, 0, 1), np.float32))
        targets = [device.create_texture(64, 64, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER) for _ in range(3)]
        return pipeline, buffer, device.create_bind_group(pipeline, 0, [BufferBinding(0, buffer)]), targets

    def test_a_submitted_frame_is_not_waited_for(self, device):
        pipeline, _buffer, group, targets = self.slow(device)
        device.wait_idle()
        self.painted(device, pipeline, group, targets[0])
        assert device.frames_pending == 1
        device.wait_idle()
        assert device.frames_pending == 0

    def test_no_more_frames_pend_than_are_allowed(self, device):
        pipeline, _buffer, group, targets = self.slow(device)
        for number in range(6):
            self.painted(device, pipeline, group, targets[number % 3])
            assert device.frames_pending <= device.frames_in_flight

    def test_a_submission_that_is_not_counted_is_never_waited_for(self, device, monkeypatch):
        pipeline, _buffer, group, targets = self.slow(device)
        device.wait_idle()
        for number in range(device.frames_in_flight):
            self.painted(device, pipeline, group, targets[number])
        waits = []
        wait_for = device.timeline.wait_for
        monkeypatch.setattr(device.timeline, 'wait_for', lambda number: waits.append(number) or wait_for(number))
        for number in range(4):
            self.painted(device, pipeline, group, targets[number % 3], counted=False)
        assert waits == []
        assert device.frames_pending == device.frames_in_flight

    def test_a_buffer_written_after_a_submit_belongs_to_the_next_frame(self, device):
        pipeline, buffer, group, targets = self.slow(device)
        self.painted(device, pipeline, group, targets[0])
        buffer.write(np.array((0, 1, 0, 1), np.float32))
        self.painted(device, pipeline, group, targets[1])
        buffer.write(np.array((0, 0, 1, 1), np.float32))
        buffer.write(np.array((1, 1, 0, 1), np.float32))
        self.painted(device, pipeline, group, targets[2])
        found = [tuple(device.read_texture(target)[32, 32][:3]) for target in targets]
        assert found == [(255, 0, 0), (0, 255, 0), (255, 255, 0)]

    def test_a_buffer_read_has_what_was_written_last(self, device):
        pipeline, buffer, group, targets = self.slow(device)
        self.painted(device, pipeline, group, targets[0])
        buffer.write(np.array((0, 1, 0, 1), np.float32))
        assert list(np.frombuffer(buffer.read(16), np.float32)) == [0, 1, 0, 1]

    def test_a_texture_written_after_a_submit_belongs_to_the_next_frame(self, device):
        pipeline = pipeline_of(device, SAMPLED, GROUPS)
        texture = device.create_texture(1, 1, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED | TextureUsage.COPY_DST)
        texture.write(np.array([[[255, 0, 0, 255]]], np.uint8))
        groups = [tint(device, pipeline), device.create_bind_group(
            pipeline, 1, [TextureBinding(0, texture), SamplerBinding(1, device.create_sampler('nearest', 'clamp'))])]
        targets = [device.create_texture(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER) for _ in range(2)]
        for number, colour in enumerate(([255, 0, 0, 255], [0, 255, 0, 255])):
            texture.write(np.array([[colour]], np.uint8))
            frame = device.begin_frame()
            with frame.render_pass(targets[number], device.create_texture(
                    8, 8, TextureFormat.DEPTH24, TextureUsage.RENDER)) as pass_:
                pass_.set_pipeline(pipeline)
                for index, group in enumerate(groups):
                    pass_.set_bind_group(index, group)
                pass_.set_vertex_buffer(0, device.create_buffer(BufferUsage.VERTEX, data=quad(0.5, (1, 1, 1, 1))))
                pass_.set_index_buffer(device.create_buffer(BufferUsage.INDEX, data=INDICES))
                pass_.draw_indexed(6)
            device.submit(frame)
        assert [tuple(device.read_texture(each)[4, 4][:2]) for each in targets] == [(255, 0), (0, 255)]

    def test_what_a_frame_in_flight_uses_is_kept_until_it_has_run(self, device):
        pipeline, buffer, group, targets = self.slow(device)
        self.painted(device, pipeline, group, targets[0])
        del buffer, group, pipeline
        gc.collect()
        for _ in range(4):
            device.submit(device.begin_frame())
        assert tuple(device.read_texture(targets[0])[32, 32][:3]) == (255, 0, 0)

    def test_a_readback_is_ready_when_its_frame_has_run(self, device):
        pipeline, _buffer, group, targets = self.slow(device)
        self.painted(device, pipeline, group, targets[0])
        frame = device.begin_frame()
        readback = frame.read_texels([(targets[0], [(5, 5)])])
        device.submit(frame)
        [found] = readback.result()
        assert list(found[0]) == [255, 0, 0, 255]

    def test_closing_with_frames_in_flight(self):
        required_compiler()
        required()
        made = VulkanDevice.create(validation=True)
        pipeline, _buffer, group, targets = self.slow(made)
        self.painted(made, pipeline, group, targets[0])
        made.close()
        assert not made.messages


PICKED = """#version 450
layout(set = 0, binding = 0) uniform Frame { vec4 tint; } frame;
layout(set = 1, binding = 0) uniform texture2D pictures[4];
layout(set = 1, binding = 1) uniform sampler filtering;
layout(location = 1) in vec2 at;
layout(location = 0) out vec4 result;
void main() { result = texture(sampler2D(pictures[int(frame.tint.r)], filtering), at); }
"""


def table_groups(count):
    return (GROUPS[0], (BindingLayout(0, BindingKind.TEXTURE_TABLE, ShaderStages.FRAGMENT, count=count),
                        BindingLayout(1, BindingKind.SAMPLER, ShaderStages.FRAGMENT)))


def solid(device, colour):
    texture = device.create_texture(1, 1, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED | TextureUsage.COPY_DST)
    texture.write(np.array([[colour]], np.uint8))
    return texture


class TestTextureTables:
    @pytest.fixture(autouse=True)
    def tables(self, device):
        if not device.texture_table_size:
            pytest.skip('%s indexes no table of textures' % (device.description,))

    def test_a_table_holds_no_more_than_the_pools_are_sized_for(self, device):
        assert 1024 <= device.texture_table_size <= 4096

    def test_a_shader_reads_the_texture_it_picks(self, device):
        pipeline = pipeline_of(device, PICKED, table_groups(4))
        textures = (solid(device, (255, 0, 0, 255)), solid(device, (0, 255, 0, 255)))
        table = device.create_bind_group(pipeline, 1, [TextureTableBinding(0, textures), SamplerBinding(1, device.create_sampler())])
        for index, colour in ((0, (255, 0, 0, 255)), (1, (0, 255, 0, 255)), (3, (255, 0, 0, 255))):
            picture = draw(device, [(pipeline, quad(0.5, (1, 1, 1, 1)), INDICES, [tint(device, pipeline, (index, 0, 0, 0)), table])])
            assert tuple(picture[4, 4]) == colour, index

    def test_a_texture_in_the_tables_of_many_groups_has_one_descriptor_made(self, device):
        pipeline = pipeline_of(device, PICKED, table_groups(4))
        red, green = solid(device, (255, 0, 0, 255)), solid(device, (0, 255, 0, 255))
        assert red.table_entry() is red.table_entry() and red.table_entry() is not green.table_entry()
        sampler = device.create_sampler()
        first = device.create_bind_group(pipeline, 1, [TextureTableBinding(0, (red, green)), SamplerBinding(1, sampler)])
        second = device.create_bind_group(pipeline, 1, [TextureTableBinding(0, (green, red)), SamplerBinding(1, sampler)])
        for table, colours in ((first, ((255, 0, 0, 255), (0, 255, 0, 255))), (second, ((0, 255, 0, 255), (255, 0, 0, 255)))):
            for index, colour in enumerate(colours):
                picture = draw(device, [(pipeline, quad(0.5, (1, 1, 1, 1)), INDICES, [tint(device, pipeline, (index, 0, 0, 0)), table])])
                assert tuple(picture[4, 4]) == colour

    def test_many_groups_with_and_without_a_table_are_made(self, device):
        pipeline = pipeline_of(device, PICKED, table_groups(1024))
        textures, sampler = (solid(device, (255, 255, 255, 255)),), device.create_sampler()
        held = [device.create_bind_group(pipeline, 1, [TextureTableBinding(0, textures), SamplerBinding(1, sampler)])
                for _ in range(48)]
        held += [tint(device, pipeline) for _ in range(700)]
        assert len(held) == 748

    def test_a_table_updated_after_a_frame_being_recorded_bound_it_is_a_copy_the_frame_does_not_see(self, device):
        pipeline = pipeline_of(device, PICKED, table_groups(4))
        red, green = solid(device, (255, 0, 0, 255)), solid(device, (0, 255, 0, 255))
        table = device.create_bind_group(pipeline, 1, [TextureTableBinding(0, (red,)), SamplerBinding(1, device.create_sampler())])
        color = device.create_texture(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER | TextureUsage.COPY_SRC)
        frame = device.begin_frame()
        with frame.render_pass(color, clear=(0.0, 0.0, 0.0, 1.0)) as pass_:
            pass_.set_pipeline(pipeline)
            pass_.set_bind_group(0, tint(device, pipeline, (0, 0, 0, 0)))
            pass_.set_bind_group(1, table)
            pass_.set_vertex_buffer(0, device.create_buffer(BufferUsage.VERTEX, data=quad(0.5, (1, 1, 1, 1))))
            pass_.set_index_buffer(device.create_buffer(BufferUsage.INDEX, data=INDICES))
            pass_.draw_indexed(len(INDICES))
        changed = device.update_texture_table(table, 0, {0: green})
        assert changed is not table
        device.submit(frame)
        assert tuple(device.read_texture(color)[4, 4]) == (255, 0, 0, 255)
        assert device.update_texture_table(changed, 0, {0: red}) is changed

    def test_a_pool_that_is_full_is_not_asked_again_until_a_set_of_its_is_freed(self, device, monkeypatch):
        pipeline = pipeline_of(device, PICKED, table_groups(4))
        held = [tint(device, pipeline) for _ in range(600)]
        asked = []
        real = device._descriptor_set
        monkeypatch.setattr(device, '_descriptor_set', lambda position, *rest: asked.append(position) or real(position, *rest))
        more = [tint(device, pipeline) for _ in range(40)]
        assert len(more) == 40 and len(asked) <= 40 + len(device._descriptor_pools)
        del held, more
        gc.collect()
        device.wait_idle()
        assert not device._full_pools

    def test_a_table_given_more_than_its_slot_holds(self, device):
        pipeline = pipeline_of(device, PICKED, table_groups(4))
        textures = (solid(device, (255, 0, 0, 255)),) * 5
        with pytest.raises(ValueError, match='holds 4'):
            device.create_bind_group(pipeline, 1, [TextureTableBinding(0, textures), SamplerBinding(1, device.create_sampler())])

    def test_a_table_with_no_texture_is_none(self):
        with pytest.raises(ValueError, match='at least one'):
            TextureTableBinding(0, ())

    def test_only_a_table_slot_holds_several(self):
        with pytest.raises(ValueError, match='one thing'):
            BindingLayout(0, BindingKind.TEXTURE, ShaderStages.FRAGMENT, count=2)


def test_a_vertex_and_an_index_buffer_set_again_in_a_pass_are_bound_once(device, monkeypatch):
    """Two draws of one mesh bind its buffers once; a draw of another binds its own, and the picture is the draws'."""
    binds = []
    monkeypatch.setattr(device, 'taped', False)
    for name in ('vkCmdBindVertexBuffers', 'vkCmdBindIndexBuffer'):
        original = getattr(vulkan_device.vk, name)
        monkeypatch.setattr(vulkan_device.vk, name, lambda *given, _original=original, _name=name: binds.append(_name) or _original(*given))
    pipeline = pipeline_of(device)
    group = tint(device, pipeline)
    first = device.create_buffer(BufferUsage.VERTEX, data=quad(0.5, (1, 0, 0, 1)))
    other = device.create_buffer(BufferUsage.VERTEX, data=quad(0.2, (0, 1, 0, 1)))
    indices = device.create_buffer(BufferUsage.INDEX, data=INDICES)
    color = device.create_texture(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER | TextureUsage.COPY_SRC)
    depth = device.create_texture(8, 8, TextureFormat.DEPTH24, TextureUsage.RENDER)
    frame = device.begin_frame()
    with frame.render_pass(color, depth) as pass_:
        pass_.set_pipeline(pipeline)
        pass_.set_bind_group(0, group)
        for buffer in (first, first, other, other):
            pass_.set_vertex_buffer(0, buffer)
            pass_.set_index_buffer(indices)
            pass_.draw_indexed(len(INDICES))
    device.submit(frame)
    assert binds.count('vkCmdBindVertexBuffers') == 2 and binds.count('vkCmdBindIndexBuffer') == 1
    assert device.read_texture(color)[4, 4, 1] == 255


def test_buffers_written_while_in_flight_are_barriered_only_where_one_is_written_twice(device, monkeypatch):
    """The copies into different buffers run with no barrier between them, the second into one buffer after one, and a later upload after all."""
    buffers = [device.create_buffer(BufferUsage.STORAGE, size=64) for _ in range(3)]
    device.timeline.wait_all()
    barriers = []
    original = VulkanDevice.barrier
    monkeypatch.setattr(VulkanDevice, 'barrier', staticmethod(lambda commands: barriers.append(1) or original(commands)))
    for each in buffers:
        each.used = device.timeline.next_number
    for number, each in enumerate(buffers):
        each.write(bytes([number + 1]) * 64)
    started = len(barriers)
    assert started == 1, 'one barrier opens the uploads, and none follows a copy into another buffer'
    buffers[1].write(bytes([9]) * 64)
    assert len(barriers) == started + 1
    device.timeline.wait_all()
    assert [bytes(each.read(64))[0] for each in buffers] == [1, 9, 3]


def test_a_frame_of_one_pass_makes_one_barrier_call_ahead_of_it_and_one_as_it_is_submitted(device, monkeypatch):
    """The earlier writes and the layouts of the attachments are one call before the pass, and the layouts back are one at the end of the frame."""
    calls = []
    monkeypatch.setattr(device, 'taped', False)
    original = vulkan_device.vk.vkCmdPipelineBarrier
    monkeypatch.setattr(vulkan_device.vk, 'vkCmdPipelineBarrier', lambda *given: calls.append(given) or original(*given))
    color = device.create_texture(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER | TextureUsage.COPY_SRC)
    extra = device.create_texture(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER | TextureUsage.COPY_SRC)
    depth = device.create_texture(8, 8, TextureFormat.DEPTH24, TextureUsage.RENDER)
    frame = device.begin_frame()
    calls.clear()
    with frame.render_pass(color, depth, extra_colors=[extra]):
        inside = len(calls)
    assert inside == 1 and len(calls) == 1
    commands = frame.commands
    device.submit(frame)
    made = [each for each in calls if each[0] is commands]
    assert len(made) == 2
    before, after = made
    assert before[4] == 1 and before[8] >= 2 and after[4] == 0 and after[8] == before[8]
    assert device.read_texture(color).shape == (8, 8, 4)


#: Writes the column and row of the point the fragment stage ran at, which is the middle of what one run covers.
POSITION = """#version 450
layout(location = 0) out vec4 result;
void main() { result = vec4(floor(gl_FragCoord.xy) / 255.0, 0.0, 1.0); }
"""


class TestShadingRate:
    def passes(self, device, *rates):
        """The picture of a quad drawn in each of a frame's passes, one for each of ``rates``; None sets no rate."""
        pipeline = pipeline_of(device, POSITION, groups=())
        verts = device.create_buffer(BufferUsage.VERTEX, data=quad(0.5, (1, 1, 1, 1)))
        indices = device.create_buffer(BufferUsage.INDEX, data=INDICES)
        frame = device.begin_frame()
        drawn = []
        for rate in rates:
            color = device.create_texture(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER | TextureUsage.COPY_SRC)
            depth = device.create_texture(8, 8, TextureFormat.DEPTH24, TextureUsage.RENDER)
            with frame.render_pass(color, depth, clear=(0.0, 0.0, 0.0, 1.0)) as pass_:
                if rate is not None:
                    pass_.set_shading_rate(*rate)
                pass_.set_pipeline(pipeline)
                pass_.set_vertex_buffer(0, verts)
                pass_.set_index_buffer(indices)
                pass_.draw_indexed(len(INDICES))
            drawn.append(color)
        device.submit(frame)
        return [device.read_texture(each).astype(int) for each in drawn]

    @staticmethod
    def pairs_alike(line):
        return all(line[at] == line[at + 1] for at in range(0, len(line), 2))

    def test_every_pixel_is_shaded_unless_a_pass_says_otherwise(self, device):
        picture, = self.passes(device, None)
        assert list(picture[0, :, 0]) == list(range(8))
        assert list(picture[:, 0, 1]) == list(range(8))

    def test_two_by_one_shades_once_for_each_pair_across(self, device):
        if not device.coarse_shading:
            pytest.skip('the device has no fragment shading rate')
        picture, = self.passes(device, (2, 1))
        across, down = picture[0, :, 0], picture[:, 0, 1]
        assert self.pairs_alike(across) and len(set(across)) == 4, across
        assert len(set(down)) == 8, down

    def test_two_by_two_shades_once_for_each_block_of_four(self, device):
        if not device.coarse_shading:
            pytest.skip('the device has no fragment shading rate')
        picture, = self.passes(device, (2, 2))
        across, down = picture[0, :, 0], picture[:, 0, 1]
        assert self.pairs_alike(across) and self.pairs_alike(down)
        assert len(set(across)) == len(set(down)) == 4

    def test_a_pass_starts_at_every_pixel_whatever_the_one_before_it_set(self, device):
        if not device.coarse_shading:
            pytest.skip('the device has no fragment shading rate')
        coarse, after = self.passes(device, (2, 1), None)
        assert len(set(coarse[0, :, 0])) == 4
        assert list(after[0, :, 0]) == list(range(8))

    def test_one_by_one_is_accepted_by_every_device(self, device, monkeypatch):
        monkeypatch.setattr(device, 'coarse_shading', False)
        picture, = self.passes(device, (1, 1))
        assert list(picture[0, :, 0]) == list(range(8))

    def test_a_device_without_a_fragment_shading_rate_refuses_another(self, device, monkeypatch):
        monkeypatch.setattr(device, 'coarse_shading', False)
        with pytest.raises(DeviceUnavailable):
            self.passes(device, (2, 1))


def test_staging_memory_is_made_without_clearing_it(device, monkeypatch):
    """A staging buffer is written by the upload that needs it: clearing the whole of it first is a megabyte of writes for each new one."""
    made = []
    inner = device.create_buffer

    def spy(usage, *given, **named):
        made.append((usage, named.get('clear', True)))
        return inner(usage, *given, **named)

    texture = device.create_texture(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED | TextureUsage.COPY_DST | TextureUsage.COPY_SRC)
    # Staging memory that an earlier upload has room left in is written to before a new buffer is made.
    device.timeline.wait_all()
    device.timeline._free.clear()
    monkeypatch.setattr(device, 'create_buffer', spy)
    picture = np.arange(8 * 8 * 4, dtype=np.uint8).reshape(8, 8, 4)
    texture.write(picture)
    staged = [clear for usage, clear in made if usage == BufferUsage.COPY_SRC]
    assert staged == [False]
    assert np.array_equal(device.read_texture(texture), picture)
