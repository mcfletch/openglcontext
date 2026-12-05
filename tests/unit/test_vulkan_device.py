"""The render device interface over Vulkan: small pictures read back, with the validation layer watching.

The drawing cases are those of ``test_rhi_webgpu.py`` with the shader in
Vulkan GLSL.  They run on lavapipe or a GPU, whichever
``OPENGLCONTEXT_VULKAN_ADAPTER`` and ``LIBGL_ALWAYS_SOFTWARE`` choose, and are
skipped where there is no Vulkan 1.3 device, no ``OpenGL.vk`` or no GLSL
compiler.
"""

import shutil

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.backends.vulkan.device import VulkanDevice, choose_adapter  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.render.device import (  # noqa: E402 after the skip
    BindingKind, BindingLayout, BlendState, BufferBinding, BufferUsage, CompareFunction,
    ComputePipelineDescription, CullMode, DepthState, DeviceClosed, DeviceUnavailable, FrontFace,
    PipelineDescription, ProgramDescription, SamplerBinding, ShaderStage, ShaderStages, ShaderStageSource,
    SourceProgram, TextureBinding, TextureFormat, TextureUsage, VertexAttribute, VertexFormat, VertexLayout,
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


@pytest.fixture(scope='module')
def shared():
    if not (shutil.which('glslangValidator') or shutil.which('glslang')):
        pytest.skip('no GLSL to SPIR-V compiler')
    required()
    device = VulkanDevice.create(validation=True)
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

    def test_texels_are_read_back_with_a_frame(self, device):
        color = device.create_texture(4, 4, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER | TextureUsage.COPY_SRC)
        other = device.create_texture(4, 4, TextureFormat.RGBA8_UNORM, TextureUsage.COPY_DST | TextureUsage.COPY_SRC)
        frame = device.begin_frame()
        with frame.render_pass(color, clear=(0.0, 1.0, 0.0, 1.0)):
            pass
        frame.copy_texture(color, other, 2, 2, destination_origin=(2, 2))
        readback = frame.read_texels([(other, [(3, 3)])])
        device.submit(frame)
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
        with pytest.raises(ValueError, match='do not fit'):
            texture.write(np.zeros((3, 3, 4), np.uint8))

    def test_a_bind_group_missing_a_slot(self, device):
        pipeline = pipeline_of(device, SAMPLED, GROUPS)
        with pytest.raises(ValueError, match='takes the slots'):
            device.create_bind_group(pipeline, 1, [])

    def test_a_shader_that_does_not_compile(self, device):
        with pytest.raises(ValueError, match='does not compile'):
            pipeline_of(device, 'not GLSL')

    def test_a_closed_device(self):
        required()
        made = VulkanDevice.create()
        made.close()
        made.close()
        with pytest.raises(DeviceClosed):
            made.create_buffer(BufferUsage.VERTEX, 16)

    def test_an_adapter_that_is_not_there(self):
        class Properties:
            deviceType, deviceName = 1, b'A GPU'

        with pytest.raises(DeviceUnavailable, match='A GPU'):
            choose_adapter([(object(), Properties())], 'nonesuch')
