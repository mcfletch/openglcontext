"""The render device interface, and the WebGPU device behind it.

The descriptors are plain data and are checked without a device.  The live
cases make a device on the CPU adapter and draw small pictures: a triangle, a
depth test, alpha blending, a sampled texture, an indexed draw.  Every picture
is read back and compared with what the pixels have to be.
"""

import numpy as np
import pytest

from OpenGLContext.render.device import (
    BindingKind, BindingLayout, BlendFactor, BlendOperation, BlendState, BufferBinding, BufferUsage, CompareFunction,
    CullMode, DepthState, DeviceClosed, DeviceUnavailable, FrontFace, PipelineDescription, PrimitiveTopology,
    SamplerBinding, ShaderStages, SourceProgram, TextureBinding, TextureFormat, TextureUsage, VertexAttribute,
    VertexFormat, VertexLayout,
)

SHADER = """
struct Frame { tint: vec4<f32>, };
@group(0) @binding(0) var<uniform> frame: Frame;
@group(1) @binding(0) var tex: texture_2d<f32>;
@group(1) @binding(1) var smp: sampler;

struct VOut { @builtin(position) p: vec4<f32>, @location(0) c: vec4<f32>, @location(1) uv: vec2<f32>, };

@vertex fn vs(@location(0) pos: vec3<f32>, @location(1) col: vec4<f32>, @location(2) uv: vec2<f32>) -> VOut {
    var o: VOut;
    o.p = vec4<f32>(pos, 1.0);
    o.c = col;
    o.uv = uv;
    return o;
}

@fragment fn flat(i: VOut) -> @location(0) vec4<f32> { return i.c * frame.tint; }
@fragment fn sampled(i: VOut) -> @location(0) vec4<f32> { return textureSample(tex, smp, i.uv); }
"""


def vertices(*rows):
    return np.array(rows, dtype=np.float32)


QUAD = lambda z, colour: vertices(                       # noqa: E731 a fixture's one-line builder
    (-1, -1, z, *colour, 0, 1), (1, -1, z, *colour, 1, 1),
    (1, 1, z, *colour, 1, 0), (-1, 1, z, *colour, 0, 0),
)
QUAD_INDICES = np.array([0, 1, 2, 0, 2, 3], dtype=np.uint32)
LAYOUT = VertexLayout(stride=36, attributes=(
    VertexAttribute(VertexFormat.FLOAT32X3, 0, 0),
    VertexAttribute(VertexFormat.FLOAT32X4, 12, 1),
    VertexAttribute(VertexFormat.FLOAT32X2, 28, 2),
))


GROUPS = (
    (BindingLayout(0, BindingKind.UNIFORM, ShaderStages.GRAPHICS),),
    (BindingLayout(0, BindingKind.TEXTURE, ShaderStages.FRAGMENT), BindingLayout(1, BindingKind.SAMPLER, ShaderStages.FRAGMENT)),
)


class TestDescriptors:
    def test_a_binding_layout_names_its_kind_and_stage(self):
        assert GROUPS[0][0].kind is BindingKind.UNIFORM
        assert GROUPS[1][1].visibility is ShaderStages.FRAGMENT

    def test_a_binding_kind_that_is_a_string_is_refused_by_value(self):
        with pytest.raises(TypeError, match="BindingKind.*'image'"):
            BindingLayout(0, 'image', ShaderStages.FRAGMENT)

    def test_a_binding_stage_that_is_a_string_is_refused_by_value(self):
        with pytest.raises(TypeError, match="ShaderStages.*'fragment'"):
            BindingLayout(0, BindingKind.UNIFORM, 'fragment')

    def test_a_buffer_usage_is_a_set_of_flags(self):
        usage = BufferUsage.VERTEX | BufferUsage.COPY_DST
        assert BufferUsage.VERTEX in usage
        assert BufferUsage.INDEX not in usage

    def test_a_vertex_layout_knows_its_stride_and_locations(self):
        assert LAYOUT.stride == 36
        assert [a.location for a in LAYOUT.attributes] == [0, 1, 2]

    def test_a_blend_state_is_alpha_over_by_default(self):
        blend = BlendState.alpha_over()
        assert (blend.source, blend.destination) == (BlendFactor.SRC_ALPHA, BlendFactor.ONE_MINUS_SRC_ALPHA)

    def test_a_pipeline_description_defaults_to_filled_opaque_triangles(self):
        description = PipelineDescription(program=SourceProgram.of(SHADER, 'vs', 'flat'), vertex_layouts=(LAYOUT,))
        assert description.topology is PrimitiveTopology.TRIANGLE_LIST
        assert description.cull is CullMode.NONE
        assert description.blend is None
        assert description.depth is None


def webgpu_unavailable():
    """Why this machine has no WebGPU software adapter, or None where it has one."""
    from OpenGLContext.renderapi.webgpu import device as webgpudevice

    try:
        webgpudevice.WebGPUDevice.create(prefer='software').close()
    except DeviceUnavailable as err:
        return str(err)
    return None


@pytest.fixture(scope='module')
def device(webgpu_device_shared):
    return webgpu_device_shared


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


def tint_group(device, pipeline, tint=(1, 1, 1, 1)):
    buffer = device.create_buffer(BufferUsage.UNIFORM, data=np.array(tint, np.float32))
    return device.create_bind_group(pipeline, 0, [BufferBinding(0, buffer)])


def texture_group(device, pipeline, texels):
    texture = device.create_texture(2, 2, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED | TextureUsage.COPY_DST)
    texture.write(texels)
    sampler = device.create_sampler(filter='nearest', wrap='clamp')
    return device.create_bind_group(
        pipeline, 1, [TextureBinding(0, texture), SamplerBinding(1, sampler)])


def flat_pipeline(device, **overrides):
    return device.create_pipeline(PipelineDescription(
        program=SourceProgram.of(SHADER, 'vs', 'flat'), vertex_layouts=(LAYOUT,),
        bind_groups=GROUPS[:1], color_formats=(TextureFormat.RGBA8_UNORM,), depth_format=TextureFormat.DEPTH24, **overrides))


class TestDepthBias:
    def test_a_whole_bias_makes_the_pipeline(self, device):
        assert flat_pipeline(device, depth=DepthState(write=True, compare=CompareFunction.LESS, bias=2.0, slope_bias=1.5))

    def test_a_bias_of_part_of_a_step_is_unavailable(self, device):
        with pytest.raises(DeviceUnavailable, match='whole number'):
            flat_pipeline(device, depth=DepthState(write=True, compare=CompareFunction.LESS, bias=0.5))


class TestDrawing:
    def test_a_quad_covers_the_target_in_its_colour(self, device):
        pipeline = flat_pipeline(device)
        picture = draw(device, [(pipeline, QUAD(0.5, (1, 0, 0, 1)), QUAD_INDICES,
                                 [tint_group(device, pipeline)])])
        assert picture.shape == (8, 8, 4)
        assert (picture == [255, 0, 0, 255]).all()

    def test_the_clear_colour_shows_where_nothing_is_drawn(self, device):
        picture = draw(device, [], clear=(0.0, 0.0, 1.0, 1.0))
        assert (picture == [0, 0, 255, 255]).all()

    def test_a_nearer_quad_hides_a_farther_one_whatever_the_order(self, device):
        pipeline = flat_pipeline(device, depth=DepthState(write=True, compare=CompareFunction.LESS))
        group = tint_group(device, pipeline)
        near, far = QUAD(0.2, (0, 1, 0, 1)), QUAD(0.8, (1, 0, 0, 1))
        for order in ((near, far), (far, near)):
            picture = draw(device, [(pipeline, v, QUAD_INDICES, [group]) for v in order])
            assert (picture == [0, 255, 0, 255]).all()

    def test_alpha_blending_mixes_a_translucent_quad_with_what_is_behind(self, device):
        opaque = flat_pipeline(device, depth=DepthState(write=True, compare=CompareFunction.LESS))
        glass = flat_pipeline(device, depth=DepthState(write=False, compare=CompareFunction.LESS),
                              blend=BlendState.alpha_over())
        group = tint_group(device, opaque)
        picture = draw(device, [
            (opaque, QUAD(0.8, (1, 0, 0, 1)), QUAD_INDICES, [group]),
            (glass, QUAD(0.2, (0, 0, 1, 0.5)), QUAD_INDICES, [group]),
        ])
        assert abs(int(picture[4, 4, 0]) - 128) <= 1
        assert abs(int(picture[4, 4, 2]) - 128) <= 1

    def test_a_uniform_changes_the_colour(self, device):
        pipeline = flat_pipeline(device)
        picture = draw(device, [(pipeline, QUAD(0.5, (1, 1, 1, 1)), QUAD_INDICES,
                                 [tint_group(device, pipeline, (0.0, 1.0, 0.0, 1.0))])])
        assert (picture == [0, 255, 0, 255]).all()

    def test_a_sampled_texture_is_read_by_nearest_filtering(self, device):
        pipeline = device.create_pipeline(PipelineDescription(program=SourceProgram.of(SHADER, 'vs', 'sampled'), vertex_layouts=(LAYOUT,), bind_groups=GROUPS, depth_format=TextureFormat.DEPTH24, color_formats=(TextureFormat.RGBA8_UNORM,)))
        texels = np.array([[[255, 0, 0, 255], [0, 255, 0, 255]],
                           [[0, 0, 255, 255], [255, 255, 255, 255]]], np.uint8)
        picture = draw(device, [(pipeline, QUAD(0.5, (1, 1, 1, 1)), QUAD_INDICES,
                                 [tint_group(device, pipeline), texture_group(device, pipeline, texels)])])
        assert tuple(picture[1, 1]) == (255, 0, 0, 255)
        assert tuple(picture[1, 6]) == (0, 255, 0, 255)
        assert tuple(picture[6, 1]) == (0, 0, 255, 255)
        assert tuple(picture[6, 6]) == (255, 255, 255, 255)

    def test_back_faces_can_be_culled(self, device):
        pipeline = flat_pipeline(device, cull=CullMode.BACK, front_face=FrontFace.CCW)
        group = tint_group(device, pipeline)
        front = QUAD_INDICES
        back = QUAD_INDICES.reshape(-1, 3)[:, ::-1].ravel().copy()
        mesh = QUAD(0.5, (1, 0, 0, 1))
        shown = draw(device, [(pipeline, mesh, front, [group])])
        hidden = draw(device, [(pipeline, mesh, back, [group])])
        assert (shown == [255, 0, 0, 255]).all()
        assert (hidden == [0, 0, 0, 255]).all()


class TestDynamicOffsets:
    """One uniform buffer holds every draw's block; each draw is given its offset."""

    def pipeline(self, device):
        groups = ((BindingLayout(0, BindingKind.UNIFORM, ShaderStages.GRAPHICS, dynamic=True),),)
        return device.create_pipeline(PipelineDescription(program=SourceProgram.of(SHADER, 'vs', 'flat'), vertex_layouts=(LAYOUT,), bind_groups=groups, depth_format=TextureFormat.DEPTH24, color_formats=(TextureFormat.RGBA8_UNORM,)))

    def test_a_binding_layout_can_be_dynamic(self):
        assert BindingLayout(0, BindingKind.UNIFORM, ShaderStages.GRAPHICS, dynamic=True).dynamic
        assert not BindingLayout(0, BindingKind.UNIFORM, ShaderStages.GRAPHICS).dynamic

    def test_two_draws_read_two_blocks_of_one_buffer(self, device):
        pipeline = self.pipeline(device)
        alignment = device.uniform_alignment
        blocks = bytearray(alignment * 2)
        blocks[0:16] = np.array([1, 0, 0, 1], np.float32).tobytes()
        blocks[alignment:alignment + 16] = np.array([0, 1, 0, 1], np.float32).tobytes()
        buffer = device.create_buffer(BufferUsage.UNIFORM, data=bytes(blocks))
        group = device.create_bind_group(pipeline, 0, [BufferBinding(0, buffer, size=16)])
        color = device.create_texture(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER | TextureUsage.COPY_SRC)
        depth = device.create_texture(8, 8, TextureFormat.DEPTH24, TextureUsage.RENDER)
        left = vertices((-1, -1, 0.5, 1, 1, 1, 1, 0, 0), (0, -1, 0.5, 1, 1, 1, 1, 0, 0),
                        (0, 1, 0.5, 1, 1, 1, 1, 0, 0), (-1, 1, 0.5, 1, 1, 1, 1, 0, 0))
        right = vertices((0, -1, 0.5, 1, 1, 1, 1, 0, 0), (1, -1, 0.5, 1, 1, 1, 1, 0, 0),
                         (1, 1, 0.5, 1, 1, 1, 1, 0, 0), (0, 1, 0.5, 1, 1, 1, 1, 0, 0))
        frame = device.begin_frame()
        with frame.render_pass(color, depth) as pass_:
            pass_.set_pipeline(pipeline)
            for offset, mesh in ((0, left), (alignment, right)):
                pass_.set_bind_group(0, group, offsets=(offset,))
                pass_.set_vertex_buffer(0, device.create_buffer(BufferUsage.VERTEX, data=mesh))
                pass_.set_index_buffer(device.create_buffer(BufferUsage.INDEX, data=QUAD_INDICES))
                pass_.draw_indexed(6)
        device.submit(frame)
        picture = device.read_texture(color)
        assert tuple(picture[4, 1]) == (255, 0, 0, 255)
        assert tuple(picture[4, 6]) == (0, 255, 0, 255)

    def test_the_offset_alignment_is_a_power_of_two_the_device_reports(self, device):
        alignment = device.uniform_alignment
        assert alignment >= 16 and alignment & (alignment - 1) == 0


class TestTheDeviceItself:
    def test_it_names_the_adapter(self, device):
        assert device.description
        assert device.api == 'webgpu'

    def test_a_buffer_remembers_its_size(self, device):
        buffer = device.create_buffer(BufferUsage.VERTEX, data=np.zeros(10, np.float32))
        assert buffer.size == 40

    def test_a_texture_remembers_its_size_and_format(self, device):
        texture = device.create_texture(5, 3, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED)
        assert (texture.width, texture.height, texture.format) == (5, 3, TextureFormat.RGBA8_UNORM)

    def test_a_texture_upload_of_the_wrong_shape_is_refused(self, device):
        texture = device.create_texture(2, 2, TextureFormat.RGBA8_UNORM,
                                        TextureUsage.SAMPLED | TextureUsage.COPY_DST)
        with pytest.raises(ValueError, match=r'\(3, 3, 4\).*2x2 texture'):
            texture.write(np.zeros((3, 3, 4), np.uint8))

    def test_a_region_of_a_texture_can_be_written(self, device):
        texture = device.create_texture(4, 4, TextureFormat.RGBA8_UNORM,
                                        TextureUsage.COPY_DST | TextureUsage.COPY_SRC)
        texture.write(np.zeros((4, 4, 4), np.uint8))
        texture.write(np.full((2, 3, 4), 200, np.uint8), x=1, y=2)
        picture = device.read_texture(texture)
        assert (picture[2:4, 1:4] == 200).all()
        assert int(picture.sum()) == 200 * 4 * 6

    def test_a_region_past_the_texture_edge_is_refused(self, device):
        texture = device.create_texture(4, 4, TextureFormat.RGBA8_UNORM,
                                        TextureUsage.SAMPLED | TextureUsage.COPY_DST)
        with pytest.raises(ValueError, match='past the 4x4 texture'):
            texture.write(np.zeros((2, 2, 4), np.uint8), x=3, y=0)

    def test_a_closed_device_refuses_work(self):
        from OpenGLContext.renderapi.webgpu import device as webgpudevice

        reason = webgpu_unavailable()
        if reason:
            pytest.skip(reason)
        made = webgpudevice.WebGPUDevice.create(prefer='software')
        made.close()
        with pytest.raises(DeviceClosed):
            made.create_buffer(BufferUsage.VERTEX, data=np.zeros(4, np.float32))


class FakeAdapter:
    def __init__(self, name, kind, backend='Vulkan'):
        self.info = {'device': name, 'adapter_type': kind, 'backend_type': backend}


ADAPTERS = [
    FakeAdapter('Radeon 8060S (RADV)', 'IntegratedGPU'),
    FakeAdapter('llvmpipe (LLVM 20)', 'CPU'),
    FakeAdapter('Radeon 8060S (radeonsi)', 'Unknown', 'OpenGL'),
]


class NoDeviceAdapter(FakeAdapter):
    """An adapter wgpu lists and then cannot make a device on, as its OpenGL backend is where the driver gives it no compute."""
    features: set[str] = set()
    limits: dict[str, int] = {}

    def request_device_sync(self, **kwargs):
        raise RuntimeError('Request device failed (3): Validation Error\n\nCaused by:\n  Parent device is lost')


def test_an_adapter_that_makes_no_device_is_an_unavailable_device():
    from OpenGLContext.renderapi.webgpu.device import WebGPUDevice

    with pytest.raises(DeviceUnavailable, match=r'(?s)a GL adapter.*OpenGL.*Parent device is lost'):
        WebGPUDevice(NoDeviceAdapter('a GL adapter', 'Unknown', 'OpenGL'))


class TestAdapterChoice:
    @pytest.fixture
    def choose(self):
        from OpenGLContext.renderapi.webgpu.device import choose_adapter

        return choose_adapter

    def test_hardware_is_the_default(self, choose):
        assert choose(ADAPTERS, environ={}).info['device'] == 'Radeon 8060S (RADV)'

    def test_software_asks_for_the_cpu_adapter(self, choose):
        assert choose(ADAPTERS, prefer='software', environ={}).info['device'].startswith('llvmpipe')

    def test_the_software_environment_the_gl_suite_uses_asks_for_it_too(self, choose):
        assert choose(ADAPTERS, environ={'LIBGL_ALWAYS_SOFTWARE': '1'}).info['adapter_type'] == 'CPU'

    def test_the_off_spellings_of_that_variable_do_not(self, choose):
        assert choose(ADAPTERS, environ={'LIBGL_ALWAYS_SOFTWARE': '0'}).info['adapter_type'] != 'CPU'

    def test_the_adapter_variable_outranks_the_argument(self, choose):
        found = choose(ADAPTERS, prefer='hardware', environ={'OPENGLCONTEXT_WEBGPU_ADAPTER': 'software'})
        assert found.info['adapter_type'] == 'CPU'

    def test_a_part_of_a_device_name_picks_that_adapter(self, choose):
        assert choose(ADAPTERS, prefer='radeonsi', environ={}).info['backend_type'] == 'OpenGL'

    def test_a_machine_with_only_the_opengl_backend_still_has_hardware_through_it(self, choose):
        only_gl = [FakeAdapter('Radeon 8060S (radeonsi)', 'IntegratedGPU', 'OpenGL')]
        assert choose(only_gl, prefer='hardware', environ={}) is only_gl[0]

    def test_nothing_matching_names_what_was_asked_and_what_exists(self, choose):
        with pytest.raises(DeviceUnavailable, match=r"'warp'.*llvmpipe"):
            choose(ADAPTERS, prefer='warp', environ={})

    def test_no_cpu_adapter_for_software_is_an_error(self, choose):
        with pytest.raises(DeviceUnavailable, match="software"):
            choose([ADAPTERS[0]], prefer='software', environ={})


ALL_BACKENDS = [
    FakeAdapter('Radeon 8060S (RADV)', 'IntegratedGPU'),
    FakeAdapter('llvmpipe (LLVM 20)', 'CPU'),
    FakeAdapter('Radeon 8060S (radeonsi)', 'Unknown', 'OpenGL'),
    FakeAdapter('llvmpipe (LLVM 20, 256 bits)', 'Unknown', 'OpenGL'),
    FakeAdapter('Apple M3', 'IntegratedGPU', 'Metal'),
    FakeAdapter('NVIDIA RTX 4090', 'DiscreteGPU', 'D3D12'),
    FakeAdapter('Microsoft Basic Render Driver', 'CPU', 'D3D12'),
    FakeAdapter('Mali-G78', 'Unknown', 'OpenGLES'),
]


def named(found):
    return found.info['device']


class TestAdapterBackends:
    """``vulkan``, ``opengl``, ``metal`` and ``d3d12`` name a backend, alone or with ``hardware`` or ``software``."""

    @pytest.fixture
    def choose(self):
        from OpenGLContext.renderapi.webgpu.device import choose_adapter

        return lambda asked, adapters=ALL_BACKENDS, **env: choose_adapter(adapters, asked, environ=env)

    @pytest.mark.parametrize('asked, device', [
        ('vulkan', 'Radeon 8060S (RADV)'),
        ('metal', 'Apple M3'),
        ('d3d12', 'NVIDIA RTX 4090'),
        ('dx12', 'NVIDIA RTX 4090'),
        ('opengl', 'Radeon 8060S (radeonsi)'),
        ('gl', 'Radeon 8060S (radeonsi)'),
        ('gles', 'Radeon 8060S (radeonsi)'),
        ('OpenGL', 'Radeon 8060S (radeonsi)'),
    ])
    def test_a_backend_alone_is_that_backends_hardware_adapter(self, choose, asked, device):
        assert named(choose(asked)) == device

    @pytest.mark.parametrize('asked, device', [
        ('hardware:vulkan', 'Radeon 8060S (RADV)'),
        ('software:vulkan', 'llvmpipe (LLVM 20)'),
        ('hardware:opengl', 'Radeon 8060S (radeonsi)'),
        ('software:opengl', 'llvmpipe (LLVM 20, 256 bits)'),
        ('software:d3d12', 'Microsoft Basic Render Driver'),
        ('vulkan:software', 'llvmpipe (LLVM 20)'),
        ('hardware:gles', 'Radeon 8060S (radeonsi)'),
    ])
    def test_a_kind_and_a_backend_both_hold(self, choose, asked, device):
        assert named(choose(asked)) == device

    def test_a_backend_and_a_part_of_the_name_both_hold(self, choose):
        assert named(choose('opengl:llvmpipe')) == 'llvmpipe (LLVM 20, 256 bits)'

    def test_a_backend_alone_never_picks_a_cpu_adapter_while_hardware_exists(self, choose):
        assert named(choose('d3d12')) == 'NVIDIA RTX 4090'

    def test_a_backend_with_only_a_cpu_adapter_is_refused_without_software(self, choose):
        only_cpu = [a for a in ALL_BACKENDS if named(a).startswith('Microsoft')]
        with pytest.raises(DeviceUnavailable, match='d3d12.*Microsoft Basic'):
            choose('d3d12', only_cpu)

    def test_the_environment_variable_takes_the_same_spellings(self, choose):
        assert named(choose('software', OPENGLCONTEXT_WEBGPU_ADAPTER='hardware:opengl')) == 'Radeon 8060S (radeonsi)'

    def test_hardware_alone_keeps_the_native_adapter_first(self, choose):
        assert named(choose('hardware')) == 'Radeon 8060S (RADV)'

    def test_hardware_with_no_native_adapter_falls_back_to_the_opengl_one(self, choose):
        only_gl = [a for a in ALL_BACKENDS if a.info['backend_type'] == 'OpenGL']
        assert named(choose('hardware', only_gl)) == 'Radeon 8060S (radeonsi)'

    def test_software_falls_back_to_the_opengl_cpu_adapter(self, choose):
        only_gl = [a for a in ALL_BACKENDS if a.info['backend_type'] == 'OpenGL']
        assert named(choose('software', only_gl)) == 'llvmpipe (LLVM 20, 256 bits)'

    def test_an_opengl_adapter_named_for_a_software_rasteriser_is_software(self, choose):
        from OpenGLContext.renderapi.webgpu.device import is_software

        assert is_software(ALL_BACKENDS[3])
        assert not is_software(ALL_BACKENDS[2])
        assert is_software(ALL_BACKENDS[1])

    def test_an_unknown_backend_word_is_a_name_and_names_the_adapters_when_nothing_has_it(self, choose):
        with pytest.raises(DeviceUnavailable) as raised:
            choose('hardware:directfb')
        message = str(raised.value)
        assert "'hardware:directfb'" in message
        for adapter in ALL_BACKENDS:
            assert named(adapter) in message
            assert adapter.info['backend_type'] in message

    def test_a_backend_no_adapter_has_is_refused_by_name(self, choose):
        vulkan_only = ALL_BACKENDS[:2]
        with pytest.raises(DeviceUnavailable, match="'metal'"):
            choose('metal', vulkan_only)


DEPTH_SHADER = """
struct Frame { tint: vec4<f32>, };
@group(0) @binding(0) var<uniform> frame: Frame;
@group(1) @binding(0) var maps: texture_depth_2d_array;
@group(1) @binding(1) var compare: sampler_comparison;

struct VOut { @builtin(position) p: vec4<f32>, @location(0) uv: vec2<f32>, };

@vertex fn vs(@location(0) pos: vec3<f32>, @location(1) col: vec4<f32>, @location(2) uv: vec2<f32>) -> VOut {
    var o: VOut;
    o.p = vec4<f32>(pos, 1.0);
    o.uv = uv;
    return o;
}

@vertex fn depth_only(@location(0) pos: vec3<f32>) -> @builtin(position) vec4<f32> {
    return vec4<f32>(pos, 1.0);
}

// frame.tint.x is the depth a fragment is compared as, frame.tint.y the layer read.
@fragment fn lit(i: VOut) -> @location(0) vec4<f32> {
    let seen = textureSampleCompare(maps, compare, i.uv, i32(frame.tint.y), frame.tint.x);
    return vec4<f32>(seen, seen, seen, 1.0);
}
"""
DEPTH_GROUPS = (
    (BindingLayout(0, BindingKind.UNIFORM, ShaderStages.GRAPHICS),),
    (BindingLayout(0, BindingKind.DEPTH_TEXTURE_ARRAY, ShaderStages.FRAGMENT),
     BindingLayout(1, BindingKind.COMPARISON_SAMPLER, ShaderStages.FRAGMENT)),
)


class TestMipChains:
    """A texture with mip levels, and a sampler that chooses among them and among edge rules."""

    def sampled(self, device, texture, sampler, vertices=None):
        pipeline = device.create_pipeline(PipelineDescription(program=SourceProgram.of(SHADER, 'vs', 'sampled'), vertex_layouts=(LAYOUT,), bind_groups=GROUPS, depth_format=TextureFormat.DEPTH24, color_formats=(TextureFormat.RGBA8_UNORM,)))
        group = device.create_bind_group(
            pipeline, 1, [TextureBinding(0, texture), SamplerBinding(1, sampler)])
        return draw(device, [(pipeline, QUAD(0.5, (1, 1, 1, 1)) if vertices is None else vertices,
                              QUAD_INDICES, [tint_group(device, pipeline), group])])

    @pytest.fixture
    def chain(self, device):
        """16 texels square, red; the 8 texel level is green, the 4 texel level blue."""
        texture = device.create_texture(16, 16, TextureFormat.RGBA8_UNORM,
                                        TextureUsage.SAMPLED | TextureUsage.COPY_DST, mip_levels=3)
        for level, colour in enumerate(((255, 0, 0, 255), (0, 255, 0, 255), (0, 0, 255, 255))):
            side = 16 >> level
            texture.write(np.full((side, side, 4), colour, np.uint8), level=level)
        return texture

    def test_a_texture_remembers_its_levels(self, chain):
        assert chain.mip_levels == 3

    def test_a_texture_has_one_level_unless_it_is_given_more(self, device):
        assert device.create_texture(4, 4, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED).mip_levels == 1

    def test_more_levels_than_the_size_allows_are_refused(self, device):
        with pytest.raises(ValueError, match='4 mip levels do not fit a 4x4 texture'):
            device.create_texture(4, 4, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED, mip_levels=4)

    def test_a_level_past_the_chain_is_refused(self, device, chain):
        with pytest.raises(ValueError, match='mip level 3 is not in a texture of 3 levels'):
            chain.write(np.zeros((2, 2, 4), np.uint8), level=3)

    def test_an_array_that_fits_level_zero_but_not_the_level_is_refused(self, device, chain):
        with pytest.raises(ValueError, match='past the 8x8 texture'):
            chain.write(np.zeros((16, 16, 4), np.uint8), level=1)

    def test_a_minified_sample_reads_the_level_the_pixels_ask_for(self, device, chain):
        sampler = device.create_sampler(filter='nearest', wrap='clamp')
        picture = self.sampled(device, chain, sampler)   # 16 texels across 8 pixels: level 1
        assert tuple(picture[4, 4]) == (0, 255, 0, 255)

    def test_a_sampler_limited_to_one_level_reads_level_zero(self, device, chain):
        sampler = device.create_sampler(filter='nearest', wrap='clamp', mip_levels=1)
        picture = self.sampled(device, chain, sampler)
        assert tuple(picture[4, 4]) == (255, 0, 0, 255)

    def test_the_minification_filter_may_differ_from_the_magnification_one(self, device):
        columns = np.zeros((32, 32, 4), np.uint8)
        columns[:, 0::2] = (255, 0, 0, 255)
        columns[:, 1::2] = (0, 255, 0, 255)
        texture = device.create_texture(32, 32, TextureFormat.RGBA8_UNORM,
                                        TextureUsage.SAMPLED | TextureUsage.COPY_DST)
        texture.write(columns)
        # Four texels to the pixel and one level: the minification filter picks.
        smooth = device.create_sampler(filter='linear', wrap='clamp')
        crisp = device.create_sampler(filter='linear', min_filter='nearest', wrap='clamp')
        assert self.sampled(device, texture, smooth)[4, 4, 0] not in (0, 255)
        assert self.sampled(device, texture, crisp)[4, 4, 0] in (0, 255)

    def edge_rows(self, device, **wraps):
        texture = device.create_texture(2, 1, TextureFormat.RGBA8_UNORM,
                                        TextureUsage.SAMPLED | TextureUsage.COPY_DST)
        texture.write(np.array([[[255, 0, 0, 255], [0, 255, 0, 255]]], np.uint8))
        wide = vertices(
            (-1, -1, 0.5, 1, 1, 1, 1, 0, 1), (1, -1, 0.5, 1, 1, 1, 1, 2, 1),
            (1, 1, 0.5, 1, 1, 1, 1, 2, 0), (-1, 1, 0.5, 1, 1, 1, 1, 0, 0))
        sampler = device.create_sampler(filter='nearest', **wraps)
        row = self.sampled(device, texture, sampler, wide)[4]
        return ['r' if px[0] == 255 else 'g' for px in row]

    def test_repeat_along_s_repeats_the_texture(self, device):
        assert self.edge_rows(device, wrap='repeat') == list('rrggrrgg')

    def test_clamp_along_s_holds_the_last_texel(self, device):
        assert self.edge_rows(device, wrap='clamp') == list('rrgggggg')

    def test_mirror_along_s_turns_the_texture_about(self, device):
        assert self.edge_rows(device, wrap='mirror') == list('rrggggrr')

    def test_a_separate_wrap_along_t_leaves_s_alone(self, device):
        assert self.edge_rows(device, wrap='repeat', wrap_t='clamp') == list('rrggrrgg')

    def test_an_unknown_wrap_along_t_is_refused_by_name(self, device):
        with pytest.raises(ValueError, match="wrap 'sticky'"):
            device.create_sampler(wrap='repeat', wrap_t='sticky')

    def test_an_unknown_minification_filter_is_refused_by_name(self, device):
        with pytest.raises(ValueError, match="min_filter 'cubic'"):
            device.create_sampler(min_filter='cubic')

    def test_a_sampler_must_read_a_level(self, device):
        with pytest.raises(ValueError, match='at least one mip level, not 0'):
            device.create_sampler(mip_levels=0)


INSTANCE_SHADER = """
@group(0) @binding(0) var<storage, read> tints: array<vec4<f32>>;

struct VOut { @builtin(position) p: vec4<f32>, @location(0) @interpolate(flat) c: vec4<f32>, };

// Instance i is a quad over the horizontal band i of four, in the colour tints[i].
@vertex fn vs(@location(0) pos: vec3<f32>, @builtin(instance_index) i: u32) -> VOut {
    var o: VOut;
    o.p = vec4<f32>(pos.x, pos.y * 0.25 + 0.75 - 0.5 * f32(i), 0.5, 1.0);
    o.c = tints[i];
    return o;
}

@fragment fn fs(i: VOut) -> @location(0) vec4<f32> { return i.c; }
"""
INSTANCE_LAYOUT = VertexLayout(stride=12, attributes=(VertexAttribute(VertexFormat.FLOAT32X3, 0, 0),))


CUBE_SHADER = """
struct Frame { look: vec4<f32>, index: vec4<f32>, };
@group(0) @binding(0) var<uniform> frame: Frame;
@group(1) @binding(0) var cubes: texture_depth_cube_array;
@group(1) @binding(1) var compare: sampler_comparison;

struct VOut { @builtin(position) p: vec4<f32>, };

@vertex fn vs(@location(0) pos: vec3<f32>, @location(1) col: vec4<f32>, @location(2) uv: vec2<f32>) -> VOut {
    var o: VOut;
    o.p = vec4<f32>(pos, 1.0);
    return o;
}

@vertex fn depth_only(@location(0) pos: vec3<f32>) -> @builtin(position) vec4<f32> {
    return vec4<f32>(pos, 1.0);
}

// frame.look.xyz is the direction read, frame.look.w the depth it is compared as, frame.index.x the cube.
@fragment fn lit(i: VOut) -> @location(0) vec4<f32> {
    let seen = textureSampleCompareLevel(cubes, compare, frame.look.xyz, i32(frame.index.x), frame.look.w);
    return vec4<f32>(seen, seen, seen, 1.0);
}
"""
CUBE_GROUPS = (
    (BindingLayout(0, BindingKind.UNIFORM, ShaderStages.GRAPHICS),),
    (BindingLayout(0, BindingKind.DEPTH_CUBE_ARRAY, ShaderStages.FRAGMENT), BindingLayout(1, BindingKind.COMPARISON_SAMPLER, ShaderStages.FRAGMENT)),
)


class TestDepthCubes:
    """A texture of cubes: faces drawn into one layer at a time, read by direction with a depth comparison."""

    @pytest.fixture
    def cubes(self, device):
        """Two cubes with every face cleared to the far depth, as a frame's passes clear them."""
        made = device.create_texture(8, 8, TextureFormat.DEPTH32_FLOAT, TextureUsage.RENDER | TextureUsage.SAMPLED,
                                     layers=12, cube=True)
        frame = device.begin_frame()
        for layer in range(12):
            with frame.render_pass(None, made, depth_layer=layer):
                pass
        device.submit(frame)
        return made

    def write_face(self, device, cubes, layer, depth):
        pipeline = device.create_pipeline(PipelineDescription(program=SourceProgram.of(CUBE_SHADER, 'depth_only', None), vertex_layouts=(VertexLayout(stride=36, attributes=(VertexAttribute(VertexFormat.FLOAT32X3, 0, 0),)),), bind_groups=(), depth=DepthState(write=True, compare=CompareFunction.LESS), depth_format=TextureFormat.DEPTH32_FLOAT, color_formats=()))
        frame = device.begin_frame()
        with frame.render_pass(None, cubes, depth_layer=layer) as pass_:
            pass_.set_pipeline(pipeline)
            pass_.set_vertex_buffer(0, device.create_buffer(BufferUsage.VERTEX, data=QUAD(depth, (0, 0, 0, 0))))
            pass_.set_index_buffer(device.create_buffer(BufferUsage.INDEX, data=QUAD_INDICES))
            pass_.draw_indexed(6)
        device.submit(frame)

    def compared(self, device, cubes, direction, cube, reference):
        pipeline = device.create_pipeline(PipelineDescription(program=SourceProgram.of(CUBE_SHADER, 'vs', 'lit'), vertex_layouts=(LAYOUT,), bind_groups=CUBE_GROUPS, color_formats=(TextureFormat.RGBA8_UNORM,)))
        buffer = device.create_buffer(BufferUsage.UNIFORM, data=np.array(
            (*direction, reference, cube, 0, 0, 0), np.float32))
        sampler = device.create_sampler(filter='linear', wrap='clamp', compare='less-equal')
        groups = [device.create_bind_group(pipeline, 0, [BufferBinding(0, buffer)]),
                  device.create_bind_group(pipeline, 1, [TextureBinding(0, cubes), SamplerBinding(1, sampler)])]
        color = device.create_texture(4, 4, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER | TextureUsage.COPY_SRC)
        frame = device.begin_frame()
        with frame.render_pass(color, None) as pass_:
            pass_.set_pipeline(pipeline)
            for index, group in enumerate(groups):
                pass_.set_bind_group(index, group)
            pass_.set_vertex_buffer(0, device.create_buffer(BufferUsage.VERTEX, data=QUAD(0.0, (0, 0, 0, 0))))
            pass_.set_index_buffer(device.create_buffer(BufferUsage.INDEX, data=QUAD_INDICES))
            pass_.draw_indexed(6)
        device.submit(frame)
        return int(device.read_texture(color)[2, 2, 0])

    def test_a_texture_of_cubes_remembers_that_it_is_one(self, cubes):
        assert cubes.cube and cubes.layers == 12

    def test_layers_that_are_not_whole_cubes_are_refused(self, device):
        with pytest.raises(ValueError, match='multiple of 6 layers, not 8'):
            device.create_texture(8, 8, TextureFormat.DEPTH32_FLOAT, TextureUsage.RENDER, layers=8, cube=True)

    def test_a_face_holds_the_depth_drawn_into_it_and_is_read_along_its_axis(self, device, cubes):
        self.write_face(device, cubes, 6 + 0, 0.25)          # the +x face of the second cube
        assert self.compared(device, cubes, (1, 0, 0), 1, 0.1) == 255, 'in front of the stored depth'
        assert self.compared(device, cubes, (1, 0, 0), 1, 0.5) == 0, 'behind the stored depth'

    def test_a_direction_along_another_axis_reads_another_face(self, device, cubes):
        self.write_face(device, cubes, 6 + 2, 0.25)          # +y
        assert self.compared(device, cubes, (0, 1, 0), 1, 0.5) == 0
        assert self.compared(device, cubes, (1, 0, 0), 1, 0.5) == 255, 'the +x face holds nothing'
        assert self.compared(device, cubes, (0, -1, 0), 1, 0.5) == 255

    def test_one_cube_does_not_show_in_another(self, device, cubes):
        self.write_face(device, cubes, 3, 0.25)              # -y of the first cube
        assert self.compared(device, cubes, (0, -1, 0), 0, 0.5) == 0
        assert self.compared(device, cubes, (0, -1, 0), 1, 0.5) == 255


class TestInstanceDraws:
    """A draw of several instances, and a draw that starts at a later one, read a storage buffer by instance index."""

    TINTS = np.array([(1, 0, 0, 1), (0, 1, 0, 1), (0, 0, 1, 1), (1, 1, 0, 1)], np.float32)

    def instanced(self, device, drawing):
        pipeline = device.create_pipeline(PipelineDescription(program=SourceProgram.of(INSTANCE_SHADER, 'vs', 'fs'), vertex_layouts=(INSTANCE_LAYOUT,), bind_groups=((BindingLayout(0, BindingKind.STORAGE, ShaderStages.VERTEX),),), color_formats=(TextureFormat.RGBA8_UNORM,)))
        group = device.create_bind_group(pipeline, 0, [BufferBinding(
            0, device.create_buffer(BufferUsage.STORAGE, data=self.TINTS))])
        color = device.create_texture(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER | TextureUsage.COPY_SRC)
        corners = np.array([(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], np.float32)
        quad = corners[QUAD_INDICES]
        frame = device.begin_frame()
        with frame.render_pass(color, None) as pass_:
            pass_.set_pipeline(pipeline)
            pass_.set_bind_group(0, group)
            pass_.set_vertex_buffer(0, device.create_buffer(BufferUsage.VERTEX, data=quad))
            pass_.set_index_buffer(device.create_buffer(
                BufferUsage.INDEX, data=np.arange(6, dtype=np.uint32)))
            drawing(pass_)
        device.submit(frame)
        return device.read_texture(color)

    def bands(self, picture):
        return [tuple(int(v) for v in picture[row, 4, :3]) for row in (1, 3, 5, 7)]

    def test_each_instance_reads_its_own_record(self, device):
        picture = self.instanced(device, lambda pass_: pass_.draw_indexed(6, 4))
        assert self.bands(picture) == [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0)]

    def test_a_draw_can_start_at_a_later_instance(self, device):
        picture = self.instanced(device, lambda pass_: pass_.draw_indexed(6, 2, first_instance=2))
        bands = self.bands(picture)
        assert (0, 0, 255) in bands and (255, 255, 0) in bands
        assert (255, 0, 0) not in bands and (0, 255, 0) not in bands

    def test_a_draw_of_vertices_starts_at_a_later_instance_too(self, device):
        picture = self.instanced(device, lambda pass_: pass_.draw(6, 1, first_instance=1))
        bands = self.bands(picture)
        assert (0, 255, 0) in bands and (255, 0, 0) not in bands


class TestDepthArrays:
    @pytest.fixture
    def maps(self, device):
        return device.create_texture(
            8, 8, TextureFormat.DEPTH32_FLOAT, TextureUsage.RENDER | TextureUsage.SAMPLED, layers=2)

    def write_depth(self, device, maps, layer, depth):
        """A quad at ``depth`` drawn into one layer by a pass with no colour target."""
        pipeline = device.create_pipeline(PipelineDescription(program=SourceProgram.of(DEPTH_SHADER, 'depth_only', None), vertex_layouts=(VertexLayout(stride=36, attributes=(
                VertexAttribute(VertexFormat.FLOAT32X3, 0, 0),)),), bind_groups=(), depth=DepthState(write=True, compare=CompareFunction.LESS), depth_format=TextureFormat.DEPTH32_FLOAT, color_formats=()))
        frame = device.begin_frame()
        with frame.render_pass(None, maps, depth_layer=layer) as pass_:
            pass_.set_pipeline(pipeline)
            pass_.set_vertex_buffer(0, device.create_buffer(
                BufferUsage.VERTEX, data=QUAD(depth, (0, 0, 0, 0))))
            pass_.set_index_buffer(device.create_buffer(BufferUsage.INDEX, data=QUAD_INDICES))
            pass_.draw_indexed(6)
        device.submit(frame)

    def compared(self, device, maps, layer, reference):
        pipeline = device.create_pipeline(PipelineDescription(program=SourceProgram.of(DEPTH_SHADER, 'vs', 'lit'), vertex_layouts=(LAYOUT,), bind_groups=DEPTH_GROUPS, color_formats=(TextureFormat.RGBA8_UNORM,)))
        buffer = device.create_buffer(BufferUsage.UNIFORM,
                                      data=np.array((reference, layer, 0, 0), np.float32))
        sampler = device.create_sampler(filter='linear', wrap='clamp', compare='less-equal')
        groups = [device.create_bind_group(pipeline, 0, [BufferBinding(0, buffer)]),
                  device.create_bind_group(pipeline, 1, [TextureBinding(0, maps),
                                                         SamplerBinding(1, sampler)])]
        color = device.create_texture(8, 8, TextureFormat.RGBA8_UNORM,
                                      TextureUsage.RENDER | TextureUsage.COPY_SRC)
        frame = device.begin_frame()
        with frame.render_pass(color, None) as pass_:
            pass_.set_pipeline(pipeline)
            for index, group in enumerate(groups):
                pass_.set_bind_group(index, group)
            pass_.set_vertex_buffer(0, device.create_buffer(
                BufferUsage.VERTEX, data=QUAD(0.0, (0, 0, 0, 0))))
            pass_.set_index_buffer(device.create_buffer(BufferUsage.INDEX, data=QUAD_INDICES))
            pass_.draw_indexed(6)
        device.submit(frame)
        return device.read_texture(color)

    def test_a_layer_holds_the_depth_drawn_into_it(self, device, maps):
        self.write_depth(device, maps, 1, 0.25)
        assert (self.compared(device, maps, 1, 0.1)[..., 0] == 255).all(), 'in front of the stored depth'
        assert (self.compared(device, maps, 1, 0.5)[..., 0] == 0).all(), 'behind the stored depth'

    def test_a_pass_that_draws_nothing_leaves_its_layer_at_the_far_depth(self, device, maps):
        frame = device.begin_frame()
        with frame.render_pass(None, maps, depth_layer=0):
            pass
        device.submit(frame)
        assert (self.compared(device, maps, 0, 0.9)[..., 0] == 255).all()

    def test_a_depth_pass_with_no_colour_target_is_one_that_has_a_depth_target(self, device):
        with pytest.raises(ValueError, match='colour or a depth'):
            device.begin_frame().render_pass(None, None).__enter__()

    def test_a_layer_past_the_texture_is_refused(self, device, maps):
        with pytest.raises(ValueError, match='layer 2.*2 layers'):
            device.begin_frame().render_pass(None, maps, depth_layer=2).__enter__()


FLOAT_CUBES = """
struct Block { colour: vec4<f32>, direction: vec4<f32>, };
@group(0) @binding(0) var<uniform> block: Block;
@group(1) @binding(0) var cubes: texture_cube_array<f32>;
@group(1) @binding(1) var smp: sampler;
@group(1) @binding(2) var faces: texture_2d_array<f32>;

@vertex fn screen(@builtin(vertex_index) i: u32) -> @builtin(position) vec4<f32> {
    let corner = vec2<f32>(f32((i << 1u) & 2u), f32(i & 2u));
    return vec4<f32>(corner * 2.0 - 1.0, 0.0, 1.0);
}

@fragment fn fill() -> @location(0) vec4<f32> { return block.colour; }

@fragment fn along() -> @location(0) vec4<f32> {
    return textureSampleLevel(cubes, smp, block.direction.xyz, 0, 0.0);
}

// The first texel of face block.direction.x at mip level 0 of the view the group shows.
@fragment fn loaded() -> @location(0) vec4<f32> {
    return textureLoad(faces, vec2<i32>(0, 0), i32(block.direction.x), 0);
}
"""
CUBE_FLOAT_GROUPS = (
    (BindingLayout(0, BindingKind.UNIFORM, ShaderStages.FRAGMENT),),
    (BindingLayout(0, BindingKind.TEXTURE_CUBE_ARRAY, ShaderStages.FRAGMENT), BindingLayout(1, BindingKind.SAMPLER, ShaderStages.FRAGMENT),
     BindingLayout(2, BindingKind.TEXTURE_ARRAY, ShaderStages.FRAGMENT)),
)


class TestColourCubes:
    """A float texture of cubes and mip levels: drawn into a face and level at a time, written by layer, read by direction."""

    SIZE = 4
    USAGE = TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC | TextureUsage.COPY_DST

    @pytest.fixture
    def cube(self, device):
        return device.create_texture(self.SIZE, self.SIZE, TextureFormat.RGBA16_FLOAT, self.USAGE, layers=6, mip_levels=3, cube=True)

    def pipeline(self, device, entry, format_=TextureFormat.RGBA16_FLOAT):
        return device.create_pipeline(PipelineDescription(program=SourceProgram.of(FLOAT_CUBES, 'screen', entry), bind_groups=CUBE_FLOAT_GROUPS[:1] if entry == 'fill' else CUBE_FLOAT_GROUPS, color_formats=(format_,)))

    def block(self, device, pipeline, colour=(0, 0, 0, 0), direction=(0, 0, 0, 0)):
        buffer = device.create_buffer(BufferUsage.UNIFORM, data=np.array((*colour, *direction), np.float32))
        return device.create_bind_group(pipeline, 0, [BufferBinding(0, buffer)])

    def fill(self, device, cube, layer, level, colour):
        pipeline = self.pipeline(device, 'fill')
        frame = device.begin_frame()
        with frame.render_pass(cube, None, clear=(0, 0, 0, 0), color_layer=layer, color_level=level) as pass_:
            pass_.set_pipeline(pipeline)
            pass_.set_bind_group(0, self.block(device, pipeline, colour))
            pass_.draw(3)
        device.submit(frame)

    def sampled(self, device, cube, direction):
        """The colour a fragment reads along ``direction``, through a cube binding."""
        pipeline = self.pipeline(device, 'along')
        sampler = device.create_sampler(filter='linear', wrap='clamp')
        group = device.create_bind_group(pipeline, 1, [
            TextureBinding(0, cube), SamplerBinding(1, sampler),
            TextureBinding(2, cube)])
        target = device.create_texture(2, 2, TextureFormat.RGBA16_FLOAT, TextureUsage.RENDER | TextureUsage.COPY_SRC)
        frame = device.begin_frame()
        with frame.render_pass(target, None) as pass_:
            pass_.set_pipeline(pipeline)
            pass_.set_bind_group(0, self.block(device, pipeline, direction=(*direction, 0)))
            pass_.set_bind_group(1, group)
            pass_.draw(3)
        device.submit(frame)
        return device.read_texture(target)[0, 0]

    def test_a_pass_draws_into_the_face_and_level_it_is_given(self, device, cube):
        self.fill(device, cube, 2, 1, (0.25, 0.5, 2.0, 1.0))
        level_one = device.read_texture(cube, layer=2, level=1)
        assert level_one.shape == (2, 2, 4)
        assert (level_one == [0.25, 0.5, 2.0, 1.0]).all()
        assert (device.read_texture(cube, layer=2, level=0) == 0).all(), 'level 0 of the face is untouched'
        assert (device.read_texture(cube, layer=3, level=1) == 0).all(), 'the next face is untouched'

    def test_a_float_texel_is_read_back_as_the_float_that_was_drawn(self, device, cube):
        self.fill(device, cube, 0, 0, (1000.0, -0.5, 0.001, 1.0))
        got = device.read_texture(cube, layer=0, level=0)[0, 0]
        assert got[0] == 1000.0 and got[1] == -0.5 and got[2] == pytest.approx(0.001, rel=1e-3)

    def test_a_texture_written_by_layer_is_read_along_that_faces_axis(self, device, cube):
        for layer in range(6):
            cube.write(np.full((4, 4, 4), layer + 1, np.float16), layer=layer)
        assert self.sampled(device, cube, (1, 0, 0))[0] == 1.0, '+x is layer 0'
        assert self.sampled(device, cube, (0, -1, 0))[0] == 4.0, '-y is layer 3'
        assert self.sampled(device, cube, (0, 0, -1))[0] == 6.0, '-z is layer 5'

    def test_a_binding_of_one_level_shows_that_level_as_its_first(self, device, cube):
        self.fill(device, cube, 1, 0, (1, 0, 0, 1))
        self.fill(device, cube, 1, 1, (0, 1, 0, 1))
        pipeline = self.pipeline(device, 'loaded')
        group = device.create_bind_group(pipeline, 1, [
            TextureBinding(0, cube), SamplerBinding(1, device.create_sampler()),
            TextureBinding(2, cube, levels=(1, 1))])
        target = device.create_texture(2, 2, TextureFormat.RGBA16_FLOAT, TextureUsage.RENDER | TextureUsage.COPY_SRC)
        frame = device.begin_frame()
        with frame.render_pass(target, None) as pass_:
            pass_.set_pipeline(pipeline)
            pass_.set_bind_group(0, self.block(device, pipeline, direction=(1, 0, 0, 0)))
            pass_.set_bind_group(1, group)
            pass_.draw(3)
        device.submit(frame)
        assert (device.read_texture(target)[0, 0] == [0, 1, 0, 1]).all(), 'level 1 is the first level of the view'

    def test_a_layer_past_the_texture_is_refused_by_a_write(self, device, cube):
        with pytest.raises(ValueError, match='layer 6.*6 layers'):
            cube.write(np.zeros((4, 4, 4), np.float16), layer=6)

    def test_a_level_past_the_chain_is_refused_by_a_pass(self, device, cube):
        with pytest.raises(ValueError, match='mip level 3.*3 levels'):
            device.begin_frame().render_pass(cube, None, color_level=3).__enter__()

    def test_levels_past_the_chain_are_refused_by_a_binding(self, device, cube):
        pipeline = self.pipeline(device, 'loaded')
        with pytest.raises(ValueError, match='mip levels 2 to 3.*3 levels'):
            device.create_bind_group(pipeline, 1, [
                TextureBinding(0, cube), SamplerBinding(1, device.create_sampler()),
                TextureBinding(2, cube, levels=(2, 2))])


class TestKeepingDepth:
    """A second pass into the same targets, with the depth the first left."""

    def test_a_pass_that_keeps_the_depth_is_tested_against_it(self, device):
        pipeline = flat_pipeline(device, depth=DepthState(write=True, compare=CompareFunction.LESS))
        color = device.create_texture(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER | TextureUsage.COPY_SRC)
        depth = device.create_texture(8, 8, TextureFormat.DEPTH24, TextureUsage.RENDER)

        def quad(frame, z, colour, **options):
            with frame.render_pass(color, depth, **options) as pass_:
                pass_.set_pipeline(pipeline)
                pass_.set_bind_group(0, tint_group(device, pipeline))
                pass_.set_vertex_buffer(0, device.create_buffer(BufferUsage.VERTEX, data=QUAD(z, colour)))
                pass_.set_index_buffer(device.create_buffer(BufferUsage.INDEX, data=QUAD_INDICES))
                pass_.draw_indexed(6)

        frame = device.begin_frame()
        quad(frame, 0.25, (1, 0, 0, 1))
        quad(frame, 0.5, (0, 1, 0, 1), clear=None, keep_depth=True)
        device.submit(frame)
        assert (device.read_texture(color) == [255, 0, 0, 255]).all(), 'the farther quad fails against the kept depth'

    def test_a_pass_that_does_not_keep_the_depth_starts_it_again(self, device):
        pipeline = flat_pipeline(device, depth=DepthState(write=True, compare=CompareFunction.LESS))
        color = device.create_texture(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER | TextureUsage.COPY_SRC)
        depth = device.create_texture(8, 8, TextureFormat.DEPTH24, TextureUsage.RENDER)
        frame = device.begin_frame()
        for z, colour, options in ((0.25, (1, 0, 0, 1), {}), (0.5, (0, 1, 0, 1), {'clear': None})):
            with frame.render_pass(color, depth, **options) as pass_:
                pass_.set_pipeline(pipeline)
                pass_.set_bind_group(0, tint_group(device, pipeline))
                pass_.set_vertex_buffer(0, device.create_buffer(BufferUsage.VERTEX, data=QUAD(z, colour)))
                pass_.set_index_buffer(device.create_buffer(BufferUsage.INDEX, data=QUAD_INDICES))
                pass_.draw_indexed(6)
        device.submit(frame)
        assert (device.read_texture(color) == [0, 255, 0, 255]).all()


TWO_TARGETS = """
struct Block { colour: vec4<f32>, };
@group(0) @binding(0) var<uniform> block: Block;

struct Out { @location(0) first: vec4<f32>, @location(1) second: vec4<f32>, };

@vertex fn screen(@builtin(vertex_index) i: u32) -> @builtin(position) vec4<f32> {
    let corner = vec2<f32>(f32((i << 1u) & 2u), f32(i & 2u));
    return vec4<f32>(corner * 2.0 - 1.0, 0.0, 1.0);
}

@fragment fn both() -> Out {
    var out: Out;
    out.first = block.colour;
    out.second = vec4<f32>(block.colour.a * 2.0, 0.0, 0.0, 0.0);
    return out;
}
"""


class TestSeveralTargets:
    """A pass that draws into more than one colour target, blending into each."""

    USAGE = TextureUsage.RENDER | TextureUsage.COPY_SRC

    def targets(self, device):
        return (device.create_texture(4, 4, TextureFormat.RGBA16_FLOAT, self.USAGE), device.create_texture(4, 4, TextureFormat.R16_FLOAT, self.USAGE))

    def pipeline(self, device, blend=None):
        return device.create_pipeline(PipelineDescription(program=SourceProgram.of(TWO_TARGETS, 'screen', 'both'), bind_groups=((BindingLayout(0, BindingKind.UNIFORM, ShaderStages.FRAGMENT),),), blend=blend, color_formats=(TextureFormat.RGBA16_FLOAT, *(TextureFormat.R16_FLOAT,))))

    def draw(self, device, pipeline, first, second, colours, clear=(0.0, 0.0, 0.0, 1.0)):
        frame = device.begin_frame()
        with frame.render_pass(first, None, clear=clear, extra_colors=(second,)) as pass_:
            pass_.set_pipeline(pipeline)
            for colour in colours:
                buffer = device.create_buffer(BufferUsage.UNIFORM, data=np.array(colour, np.float32))
                pass_.set_bind_group(0, device.create_bind_group(pipeline, 0, [BufferBinding(0, buffer)]))
                pass_.draw(3)
        device.submit(frame)

    def test_a_fragment_writes_every_target(self, device):
        first, second = self.targets(device)
        self.draw(device, self.pipeline(device), first, second, [(0.25, 0.5, 0.75, 0.5)])
        assert device.read_texture(first)[1, 1].tolist() == [0.25, 0.5, 0.75, 0.5]
        assert device.read_texture(second)[1, 1].tolist() == [1.0]

    def test_every_target_is_cleared_to_the_colour_given(self, device):
        first, second = self.targets(device)
        self.draw(device, self.pipeline(device), first, second, [], clear=(0.0, 0.0, 0.0, 1.0))
        assert device.read_texture(first)[0, 0].tolist() == [0.0, 0.0, 0.0, 1.0]
        assert device.read_texture(second)[0, 0].tolist() == [0.0]

    def test_the_blend_applies_to_every_target(self, device):
        add = BlendState(BlendFactor.ONE, BlendFactor.ONE, BlendOperation.ADD, BlendFactor.ZERO, BlendFactor.ONE_MINUS_SRC_ALPHA)
        first, second = self.targets(device)
        self.draw(device, self.pipeline(device, add), first, second, [(0.25, 0.0, 0.0, 0.5), (0.5, 0.0, 0.0, 0.5)])
        got = device.read_texture(first)[2, 2]
        assert got[0] == pytest.approx(0.75), 'colours add'
        assert got[3] == pytest.approx(0.25), 'the alpha keeps the product of what each lets through, 1 * 0.5 * 0.5'
        assert device.read_texture(second)[2, 2][0] == pytest.approx(2.0), 'the second target adds too'

    def test_the_alpha_channel_has_an_operation_of_its_own(self, device):
        blend = BlendState(BlendFactor.ONE, BlendFactor.ONE, BlendOperation.ADD, BlendFactor.ONE, BlendFactor.ONE,
                           BlendOperation.MAX)
        first, second = self.targets(device)
        self.draw(device, self.pipeline(device, blend), first, second, [(0.25, 0.0, 0.0, 0.5), (0.5, 0.0, 0.0, 0.5)],
                  clear=(0.0, 0.0, 0.0, 0.0))
        got = device.read_texture(first)[2, 2]
        assert got[0] == pytest.approx(0.75), 'the colour adds'
        assert got[3] == pytest.approx(0.5), 'the alpha takes the larger of the source and what is there'

    def test_a_factor_of_the_blend_colours_alpha_is_drawn_with_that_alpha(self, device):
        first, second = self.targets(device)
        blend = BlendState(BlendFactor.CONSTANT_ALPHA, BlendFactor.ZERO, constant=(0.9, 0.9, 0.9, 0.5))
        self.draw(device, self.pipeline(device, blend), first, second, [(1.0, 0.0, 0.0, 1.0), (1.0, 0.0, 0.0, 1.0)],
                  clear=(0.0, 0.0, 0.0, 0.0))
        assert device.read_texture(first)[2, 2][0] == pytest.approx(0.5, abs=0.01)

    def test_colour_factors_of_the_blend_colour_and_of_its_alpha_together_are_unavailable(self, device):
        blend = BlendState(BlendFactor.CONSTANT_ALPHA, BlendFactor.CONSTANT_COLOR)
        with pytest.raises(DeviceUnavailable, match='constant-alpha'):
            self.pipeline(device, blend)


ID_SHADER = """
struct Block { id: vec4<u32>, };
@group(0) @binding(0) var<uniform> block: Block;

@vertex fn screen(@builtin(vertex_index) i: u32) -> @builtin(position) vec4<f32> {
    let corner = vec2<f32>(f32((i << 1u) & 2u), f32(i & 2u));
    return vec4<f32>(corner * 2.0 - 1.0, 0.25, 1.0);
}

@fragment fn write_id() -> @location(0) u32 { return block.id.x; }
"""


class TestReadingTexels:
    """The texels of a texture, all of them or a region: integers, depths and floats."""

    USAGE = TextureUsage.RENDER | TextureUsage.COPY_SRC

    def drawn_ids(self, device, ident):
        ids = device.create_texture(4, 4, TextureFormat.R32_UINT, self.USAGE)
        depth = device.create_texture(4, 4, TextureFormat.DEPTH32_FLOAT, self.USAGE)
        pipeline = device.create_pipeline(PipelineDescription(program=SourceProgram.of(ID_SHADER, 'screen', 'write_id'), bind_groups=((BindingLayout(0, BindingKind.UNIFORM, ShaderStages.FRAGMENT),),), depth=DepthState(write=True, compare=CompareFunction.LESS), depth_format=TextureFormat.DEPTH32_FLOAT, color_formats=(TextureFormat.R32_UINT,)))
        buffer = device.create_buffer(BufferUsage.UNIFORM, data=np.array((ident, 0, 0, 0), np.uint32))
        frame = device.begin_frame()
        with frame.render_pass(ids, depth, clear=(0, 0, 0, 0)) as pass_:
            pass_.set_pipeline(pipeline)
            pass_.set_bind_group(0, device.create_bind_group(pipeline, 0, [BufferBinding(0, buffer)]))
            pass_.draw(3)
        device.submit(frame)
        return ids, depth

    def test_an_integer_texture_reads_as_integers(self, device):
        ids, _depth = self.drawn_ids(device, 70000)
        got = device.read_texture(ids)
        assert got.dtype == np.uint32 and got.shape == (4, 4, 1)
        assert (got == 70000).all()

    def test_a_depth_texture_reads_as_the_depth_that_was_drawn(self, device):
        _ids, depth = self.drawn_ids(device, 1)
        got = device.read_texture(depth)
        assert got.shape == (4, 4, 1) and (got == 0.25).all()

    def test_a_region_is_read_where_it_is(self, device):
        texture = device.create_texture(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.COPY_SRC | TextureUsage.COPY_DST)
        texels = np.arange(8 * 8 * 4, dtype=np.uint8).reshape(8, 8, 4)
        texture.write(texels)
        got = device.read_texture(texture, region=(2, 3, 3, 2))
        assert got.shape == (2, 3, 4)
        assert (got == texels[3:5, 2:5]).all()

    def test_a_single_texel_is_a_region(self, device):
        texture = device.create_texture(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.COPY_SRC | TextureUsage.COPY_DST)
        texels = np.arange(8 * 8 * 4, dtype=np.uint8).reshape(8, 8, 4)
        texture.write(texels)
        assert device.read_texture(texture, region=(7, 7, 1, 1))[0, 0].tolist() == texels[7, 7].tolist()

    def test_a_region_past_the_level_is_refused(self, device):
        texture = device.create_texture(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.COPY_SRC)
        with pytest.raises(ValueError, match='region.*8x8'):
            device.read_texture(texture, region=(6, 0, 3, 1))


class TestReadingTexelsWithoutWaiting:
    """A frame copies single texels into a staging buffer, and the CPU reads them when the GPU has finished."""

    USAGE = TextureUsage.COPY_SRC | TextureUsage.COPY_DST

    def made(self, device, format_=TextureFormat.R32_UINT, dtype=np.uint32):
        texture = device.create_texture(8, 8, format_, self.USAGE)
        texels = (np.arange(64, dtype=dtype) * 3).reshape(8, 8, 1)
        texture.write(texels)
        return texture, texels

    def read(self, device, reads):
        frame = device.begin_frame()
        readback = frame.read_texels(reads)
        device.submit(frame)
        return readback

    def test_each_texel_is_the_one_at_its_place_with_the_first_row_at_the_top(self, device):
        texture, texels = self.made(device)
        got, = self.read(device, [(texture, [(0, 0), (7, 0), (3, 5), (7, 7)])]).result()
        assert got.dtype == np.uint32 and got.shape == (4, 1)
        assert got[:, 0].tolist() == [texels[0, 0, 0], texels[0, 7, 0], texels[5, 3, 0], texels[7, 7, 0]]

    def test_two_textures_are_two_results_in_order(self, device):
        ids, id_texels = self.made(device)
        floats, float_texels = self.made(device, TextureFormat.R32_FLOAT, np.float32)
        first, second = self.read(device, [(ids, [(1, 1)]), (floats, [(2, 3), (4, 4)])]).result()
        assert first.tolist() == [[id_texels[1, 1, 0]]]
        assert second.dtype == np.float32 and second[:, 0].tolist() == [float_texels[3, 2, 0], float_texels[4, 4, 0]]

    def test_the_copies_are_of_what_the_frame_drew_before_them(self, device):
        texture = device.create_texture(8, 8, TextureFormat.R32_UINT, self.USAGE | TextureUsage.RENDER)
        frame = device.begin_frame()
        with frame.render_pass(texture, None, clear=(9, 0, 0, 0)):
            pass
        readback = frame.read_texels([(texture, [(5, 5)])])
        device.submit(frame)
        assert readback.result()[0].tolist() == [[9]]

    def test_a_result_is_ready_once_the_gpu_has_finished(self, device):
        texture, _texels = self.made(device)
        readback = self.read(device, [(texture, [(0, 0)])])
        for _ in range(2000):
            if readback.ready():
                break
            device.wgpu.queue.on_submitted_work_done_sync()
        assert readback.ready()
        readback.result()

    def test_the_staging_buffer_goes_back_to_the_device_for_the_next_read(self, device):
        texture, _texels = self.made(device)
        self.read(device, [(texture, [(0, 0)])]).result()
        held = list(device._readback_pool)
        assert held
        self.read(device, [(texture, [(1, 1)])]).result()
        assert device._readback_pool == held or set(map(id, device._readback_pool)) == set(map(id, held))

    def test_a_result_is_asked_for_once(self, device):
        texture, _texels = self.made(device)
        readback = self.read(device, [(texture, [(0, 0)])])
        readback.result()
        with pytest.raises(RuntimeError, match='released|read'):
            readback.result()

    def test_a_released_read_gives_its_buffer_back_unread(self, device):
        texture, _texels = self.made(device)
        readback = self.read(device, [(texture, [(0, 0)])])
        readback.release()
        readback.release()
        assert readback.ready()

    def test_a_texel_outside_the_texture_is_refused(self, device):
        texture, _texels = self.made(device)
        with pytest.raises(ValueError, match='not in a 8x8'):
            device.begin_frame().read_texels([(texture, [(8, 0)])])

    def test_a_format_that_is_not_four_bytes_is_refused(self, device):
        texture = device.create_texture(4, 4, TextureFormat.RGBA16_FLOAT, self.USAGE)
        with pytest.raises(ValueError, match='4 bytes'):
            device.begin_frame().read_texels([(texture, [(0, 0)])])


VOLUME_SHADER = """
@group(0) @binding(0) var volume: texture_3d<f32>;
@group(0) @binding(1) var smp: sampler;
struct VOut { @builtin(position) p: vec4<f32>, @location(0) uv: vec2<f32>, };

@vertex fn vs(@location(0) pos: vec3<f32>, @location(1) col: vec4<f32>, @location(2) uv: vec2<f32>) -> VOut {
    var o: VOut;
    o.p = vec4<f32>(pos, 1.0);
    o.uv = uv;
    return o;
}

@fragment fn fs(i: VOut) -> @location(0) vec4<f32> { return textureSample(volume, smp, vec3<f32>(0.5, 0.5, i.uv.x)); }
"""


class TestVolumes:
    """A 3D texture is written a slice at a time and read at (s, t, r) by a 3D binding."""

    def volume(self, device):
        made = device.create_texture(2, 2, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED | TextureUsage.COPY_DST, depth=2)
        made.write(np.full((2, 2, 4), (255, 0, 0, 255), np.uint8), layer=0)
        made.write(np.full((2, 2, 4), (0, 0, 255, 255), np.uint8), layer=1)
        return made

    def across(self, device, volume, wrap_r='clamp'):
        pipeline = device.create_pipeline(PipelineDescription(program=SourceProgram.of(VOLUME_SHADER, 'vs', 'fs'), vertex_layouts=(LAYOUT,), bind_groups=((BindingLayout(0, BindingKind.TEXTURE_3D, ShaderStages.FRAGMENT), BindingLayout(1, BindingKind.SAMPLER, ShaderStages.FRAGMENT)),), color_formats=(TextureFormat.RGBA8_UNORM,)))
        sampler = device.create_sampler(filter='linear', wrap='clamp', wrap_r=wrap_r)
        group = device.create_bind_group(pipeline, 0, [TextureBinding(0, volume), SamplerBinding(1, sampler)])
        color = device.create_texture(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER | TextureUsage.COPY_SRC)
        frame = device.begin_frame()
        with frame.render_pass(color, None) as pass_:
            pass_.set_pipeline(pipeline)
            pass_.set_bind_group(0, group)
            pass_.set_vertex_buffer(0, device.create_buffer(BufferUsage.VERTEX, data=QUAD(0.0, (0, 0, 0, 0))))
            pass_.set_index_buffer(device.create_buffer(BufferUsage.INDEX, data=QUAD_INDICES))
            pass_.draw_indexed(6)
        device.submit(frame)
        return device.read_texture(color)

    def test_a_volume_remembers_its_depth(self, device):
        made = self.volume(device)
        assert made.depth == 2 and made.layers == 0

    def test_a_texture_that_is_not_a_volume_has_no_depth(self, device):
        assert device.create_texture(2, 2, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED).depth == 0

    def test_the_slices_are_read_along_r(self, device):
        picture = self.across(device, self.volume(device))
        # The quad's u runs 0 to 1 across the target and is the r coordinate here: slice centres are at 0.25 and 0.75.
        assert picture[4, :2, :3].tolist() == [[255, 0, 0]] * 2
        assert picture[4, 6:, :3].tolist() == [[0, 0, 255]] * 2
        assert picture[4, 3, :3].tolist() == [159, 0, 96], 'between two slices the colours blend'

    def test_a_volume_has_one_mip_level_and_no_layers(self, device):
        with pytest.raises(ValueError, match='one mip level and no layers'):
            device.create_texture(2, 2, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED, depth=2, layers=2)
        with pytest.raises(ValueError, match='one mip level'):
            device.create_texture(4, 4, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED, depth=2, mip_levels=2)

    def test_a_slice_past_the_depth_is_refused(self, device):
        with pytest.raises(ValueError, match='layer 2 is not in a texture of 2 layers'):
            self.volume(device).write(np.zeros((2, 2, 4), np.uint8), layer=2)


class TestDeviceLimits:
    def test_the_device_reads_more_textures_than_webgpu_guarantees_where_the_adapter_does(self, device):
        from OpenGLContext.renderapi.webgpu import device as webgpudevice

        wanted = webgpudevice._wanted_limits(device.adapter.limits)
        assert wanted['max-sampled-textures-per-shader-stage'] == webgpudevice.STAGE_TEXTURES
        assert device.wgpu.limits['max-sampled-textures-per-shader-stage'] >= webgpudevice.STAGE_TEXTURES
        assert device.wgpu.limits['max-samplers-per-shader-stage'] >= webgpudevice.GUARANTEED_STAGE_LIMIT

    def test_an_adapter_that_offers_no_more_than_the_guaranteed_limit_is_asked_for_nothing_more(self):
        from OpenGLContext.renderapi.webgpu import device as webgpudevice

        assert webgpudevice._wanted_limits({'max-sampled-textures-per-shader-stage': 16,
                                            'max-samplers-per-shader-stage': 16}) == {}

    def test_an_adapter_that_offers_a_few_more_is_asked_for_what_it_offers(self):
        from OpenGLContext.renderapi.webgpu import device as webgpudevice

        assert webgpudevice._wanted_limits({'max-sampled-textures-per-shader-stage': 20,
                                            'max-samplers-per-shader-stage': 1000}) == {
            'max-sampled-textures-per-shader-stage': 20}


class TestTheGpuTimer:
    """Two timestamps a frame writes, read back as milliseconds once the GPU has finished it."""

    def target(self, device):
        return device.create_texture(64, 64, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER | TextureUsage.COPY_SRC)

    def test_a_timer_measures_what_the_passes_between_the_stamps_cost(self, device):
        timer = device.create_timer()
        if timer is None:
            pytest.skip('this adapter has no timestamp queries')
        target = self.target(device)
        assert timer.milliseconds is None and timer.reading == 0
        frame = device.begin_frame()
        frame.stamp(timer, 0)
        with frame.render_pass(target, None, clear=(0.2, 0.4, 0.6, 1.0)):
            pass
        frame.stamp(timer, 1)
        frame.resolve(timer, tag=0.5)
        device.submit(frame)
        timer.wait()
        assert timer.reading == 1 and timer.tag == 0.5
        assert timer.milliseconds is not None and 0.0 <= timer.milliseconds < 1000.0

    def test_a_timer_asked_to_resolve_again_before_it_was_read_is_busy_and_the_frame_is_not_timed(self, device):
        timer = device.create_timer()
        if timer is None:
            pytest.skip('this adapter has no timestamp queries')
        frame = device.begin_frame()
        frame.stamp(timer, 0)
        frame.stamp(timer, 1)
        frame.resolve(timer)
        device.submit(frame)
        assert not timer.idle
        timer.wait()
        assert timer.idle

    def test_a_reading_is_counted_once_however_often_it_is_polled(self, device):
        timer = device.create_timer()
        if timer is None:
            pytest.skip('this adapter has no timestamp queries')
        frame = device.begin_frame()
        frame.stamp(timer, 0)
        frame.stamp(timer, 1)
        frame.resolve(timer)
        device.submit(frame)
        timer.wait()
        for _ in range(3):
            timer.poll()
        assert timer.reading == 1


class TestBindings:
    def pipeline(self, device, group):
        return device.create_pipeline(PipelineDescription(program=SourceProgram.of(SHADER, 'vs', 'flat'), vertex_layouts=(LAYOUT,), bind_groups=(group,)))

    def test_a_geometry_stage_is_unavailable(self, device):
        with pytest.raises(DeviceUnavailable, match='geometry'):
            self.pipeline(device, (BindingLayout(0, BindingKind.UNIFORM, ShaderStages.GEOMETRY),))

    def test_a_single_cube_binding_is_unavailable(self, device):
        with pytest.raises(DeviceUnavailable, match='texture-cube'):
            self.pipeline(device, (BindingLayout(0, BindingKind.TEXTURE_CUBE, ShaderStages.FRAGMENT),))

    def test_a_uniform_in_the_stages_of_a_draw_makes_the_pipeline(self, device):
        assert self.pipeline(device, (BindingLayout(0, BindingKind.UNIFORM, ShaderStages.VERTEX | ShaderStages.FRAGMENT),))


class TestUsages:
    def test_a_texture_format_webgpu_has_no_name_for_is_unavailable(self, device):
        with pytest.raises(DeviceUnavailable, match='rgb8unorm'):
            device.create_texture(2, 2, TextureFormat.RGB8_UNORM, TextureUsage.SAMPLED)

    def test_a_buffer_usage_with_no_wgpu_flag_is_refused_by_name(self, device):
        with pytest.raises(DeviceUnavailable, match='PIXEL_PACK'):
            device.create_buffer(BufferUsage.VERTEX | BufferUsage.PIXEL_PACK, size=16)

    def test_a_texture_usage_with_no_wgpu_flag_is_refused_by_name(self, device):
        with pytest.raises(DeviceUnavailable, match='STORAGE'):
            device.create_texture(4, 4, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED | TextureUsage.STORAGE)

    def test_a_usage_with_wgpu_flags_makes_the_resource_again_from_the_cache(self, device):
        usage = BufferUsage.UNIFORM | BufferUsage.COPY_DST
        assert device.create_buffer(usage, size=16).size == device.create_buffer(usage, size=16).size == 16
