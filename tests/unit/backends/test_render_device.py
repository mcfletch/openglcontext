"""The render device interface: its enums, descriptions and block layouts.

Nothing here needs a graphics API.  The descriptions validate themselves, the
enums carry the facts a backend maps to its own constants, and the uniform
block layout is the std140 arithmetic.
"""

import dataclasses

import pytest

from OpenGLContext.render import device
from OpenGLContext.render.device import (
    BindingKind, BindingLayout, BlendFactor, BlendOperation, BlendState, BufferUsage, ColorAttachment,
    CompareFunction, ComputePipelineDescription, DepthAttachment, DepthState, PipelineDescription, PrimitiveTopology,
    ProgramDescription, RenderPassDescription, SamplerDescription, ShaderStage, ShaderStageSource, ShaderStages,
    SourceProgram, TextureDescription, TextureDimension, TextureFormat, TextureUsage, UniformBlockLayout,
    UniformField, UniformType, VertexAttribute, VertexFormat, VertexLayout,
)


class FakeTexture:
    width = 64
    height = 32
    format = TextureFormat.RGBA8_UNORM
    layers = 0
    cube = False
    mip_levels = 1
    depth = 1
    samples = 1

    def write(self, texels, x=0, y=0, level=0, layer=0):
        raise NotImplementedError


class FakeProgram:
    description = ProgramDescription(())


class TestNoApiConstants:
    def test_every_enum_member_is_named_by_the_interface_not_a_gl_constant(self):
        enums = [value for value in vars(device).values()
                 if isinstance(value, type) and issubclass(value, __import__('enum').Enum)
                 and value.__module__ == device.__name__]
        assert len(enums) >= 14
        for enum_class in enums:
            for member in enum_class:
                assert not member.name.startswith('GL_'), member
                assert not str(member.value).startswith('GL_'), member

    def test_the_module_imports_no_graphics_api(self):
        import ast
        from pathlib import Path

        tree = ast.parse(Path(device.__file__).read_text())
        modules = [node.module or '' for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
        modules += [alias.name for node in ast.walk(tree) if isinstance(node, ast.Import)
                    for alias in node.names]
        assert not [m for m in modules if m.split('.')[0] in ('OpenGL', 'wgpu')]


class TestTextureFormat:
    @pytest.mark.parametrize(('member', 'size'), [
        (TextureFormat.R8_UNORM, 1),
        (TextureFormat.RG8_UNORM, 2),
        (TextureFormat.RGBA8_UNORM, 4),
        (TextureFormat.RGBA8_SRGB, 4),
        (TextureFormat.R16_FLOAT, 2),
        (TextureFormat.RGBA16_FLOAT, 8),
        (TextureFormat.R32_FLOAT, 4),
        (TextureFormat.RGBA32_FLOAT, 16),
        (TextureFormat.R32_UINT, 4),
        (TextureFormat.DEPTH32_FLOAT, 4),
    ])
    def test_a_readable_format_has_a_texel_size(self, member, size):
        assert member.texel_bytes == size

    @pytest.mark.parametrize('member', [TextureFormat.DEPTH24, TextureFormat.DEPTH24_STENCIL8])
    def test_a_format_with_no_defined_layout_has_no_texel_size(self, member):
        with pytest.raises(ValueError, match='no texel size'):
            assert member.texel_bytes

    def test_depth_and_stencil_are_asked_of_the_format(self):
        assert TextureFormat.DEPTH24.is_depth
        assert TextureFormat.DEPTH24_STENCIL8.is_depth
        assert TextureFormat.DEPTH24_STENCIL8.has_stencil
        assert not TextureFormat.DEPTH32_FLOAT.has_stencil
        assert not TextureFormat.RGBA8_UNORM.is_depth

    def test_srgb_is_asked_of_the_format(self):
        assert TextureFormat.RGBA8_SRGB.is_srgb
        assert TextureFormat.BGRA8_SRGB.is_srgb
        assert not TextureFormat.RGBA8_UNORM.is_srgb


class TestVertexFormat:
    def test_a_format_has_a_component_count_and_a_size(self):
        assert VertexFormat.FLOAT32X3.components == 3
        assert VertexFormat.FLOAT32X3.size == 12
        assert VertexFormat.UINT16X4.size == 8
        assert VertexFormat.UNORM8X4.size == 4

    def test_integer_formats_are_those_a_shader_reads_as_integers(self):
        assert VertexFormat.SINT32X2.is_integer
        assert VertexFormat.UINT8X4.is_integer
        assert not VertexFormat.FLOAT32X3.is_integer
        assert not VertexFormat.UNORM8X4.is_integer


class TestUsageFlags:
    def test_buffer_usages_combine(self):
        usage = BufferUsage.VERTEX | BufferUsage.COPY_DST
        assert BufferUsage.VERTEX in usage
        assert BufferUsage.INDEX not in usage

    def test_texture_usages_combine(self):
        assert TextureUsage.SAMPLED in (TextureUsage.SAMPLED | TextureUsage.RENDER)

    def test_shader_stages_combine_and_name_both_graphics_stages(self):
        assert ShaderStages.VERTEX | ShaderStages.FRAGMENT == ShaderStages.GRAPHICS
        assert ShaderStages.COMPUTE not in ShaderStages.GRAPHICS


class TestTextureDescription:
    def test_a_plain_texture_is_one_level_of_one_sample(self):
        description = TextureDescription(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED)
        assert (description.mip_levels, description.samples, description.layers) == (1, 1, 0)
        assert description.dimension is TextureDimension.D2

    def test_the_description_is_immutable(self):
        description = TextureDescription(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED)
        with pytest.raises(dataclasses.FrozenInstanceError):
            description.width = 9

    @pytest.mark.parametrize('size', [(0, 8), (8, 0), (-1, 8)])
    def test_a_size_below_one_is_refused(self, size):
        with pytest.raises(ValueError, match='size'):
            TextureDescription(*size, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED)

    def test_a_cube_is_whole_cubes_of_six_layers(self):
        TextureDescription(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED, layers=12, cube=True)
        with pytest.raises(ValueError, match='six'):
            TextureDescription(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED, layers=5, cube=True)

    def test_a_volume_has_depth_and_no_layers(self):
        TextureDescription(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED,
                           dimension=TextureDimension.D3, depth=4)
        with pytest.raises(ValueError, match='layers'):
            TextureDescription(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED,
                               dimension=TextureDimension.D3, depth=4, layers=2)

    def test_a_multisampled_texture_has_one_level(self):
        with pytest.raises(ValueError, match='multisampled'):
            TextureDescription(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER,
                               mip_levels=2, samples=4)

    def test_the_levels_cannot_pass_the_size(self):
        TextureDescription(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED, mip_levels=4)
        with pytest.raises(ValueError, match='levels'):
            TextureDescription(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED, mip_levels=5)


class TestSamplerDescription:
    def test_the_defaults_are_linear_with_repeat(self):
        sampler = SamplerDescription()
        assert sampler.mag_filter.name == 'LINEAR'
        assert sampler.min_filter.name == 'LINEAR'
        assert sampler.wrap_s.name == 'REPEAT'
        assert sampler.compare is None

    def test_an_anisotropy_below_one_is_refused(self):
        with pytest.raises(ValueError, match='anisotropy'):
            SamplerDescription(max_anisotropy=0)


class TestVertexLayout:
    def test_the_attributes_must_fit_in_the_stride(self):
        VertexLayout(12, (VertexAttribute(VertexFormat.FLOAT32X3, 0, 0),))
        with pytest.raises(ValueError, match='stride'):
            VertexLayout(8, (VertexAttribute(VertexFormat.FLOAT32X3, 0, 0),))

    def test_two_attributes_cannot_share_a_location(self):
        with pytest.raises(ValueError, match='location'):
            VertexLayout(24, (VertexAttribute(VertexFormat.FLOAT32X3, 0, 0),
                              VertexAttribute(VertexFormat.FLOAT32X3, 12, 0)))


class TestBlendState:
    def test_alpha_over_is_source_alpha_over_the_destination(self):
        blend = BlendState.alpha_over()
        assert blend.source is BlendFactor.SRC_ALPHA
        assert blend.destination is BlendFactor.ONE_MINUS_SRC_ALPHA
        assert blend.operation is BlendOperation.ADD


class TestProgramDescription:
    def stage(self, kind, entry='main'):
        return ShaderStageSource(kind, '#version 330 core\n', entry)

    def test_a_graphics_program_has_a_vertex_stage(self):
        ProgramDescription((self.stage(ShaderStage.VERTEX), self.stage(ShaderStage.FRAGMENT)))
        ProgramDescription((self.stage(ShaderStage.VERTEX),))
        with pytest.raises(ValueError, match='vertex'):
            ProgramDescription((self.stage(ShaderStage.FRAGMENT),))

    def test_a_compute_program_has_that_stage_alone(self):
        ProgramDescription((self.stage(ShaderStage.COMPUTE),))
        with pytest.raises(ValueError, match='compute'):
            ProgramDescription((self.stage(ShaderStage.COMPUTE), self.stage(ShaderStage.VERTEX)))

    def test_a_stage_appears_once(self):
        with pytest.raises(ValueError, match='twice'):
            ProgramDescription((self.stage(ShaderStage.VERTEX), self.stage(ShaderStage.VERTEX)))

    def test_a_stage_is_found_by_kind(self):
        description = ProgramDescription((self.stage(ShaderStage.VERTEX, 'vs'),))
        assert description.stage(ShaderStage.VERTEX).entry == 'vs'
        assert description.stage(ShaderStage.FRAGMENT) is None


class TestSourceProgram:
    def test_a_draw_has_a_vertex_stage_and_a_fragment_stage_of_one_text(self):
        program = SourceProgram.of('module', 'vs', 'fs', label='joined')
        assert program.description.label == 'joined'
        assert program.description.stage(ShaderStage.VERTEX).entry == 'vs'
        assert program.description.stage(ShaderStage.FRAGMENT).text == 'module'

    def test_a_depth_only_draw_has_no_fragment_stage(self):
        assert SourceProgram.of('module', 'vs').description.stage(ShaderStage.FRAGMENT) is None

    def test_a_dispatch_has_a_compute_stage_alone(self):
        program = SourceProgram.of('module', compute='main')
        assert [each.stage for each in program.description.stages] == [ShaderStage.COMPUTE]

    def test_a_fragment_stage_with_no_vertex_stage_is_refused(self):
        with pytest.raises(ValueError, match='vertex'):
            SourceProgram.of('module', fragment='fs')


class TestComputePipelineDescription:
    def test_it_holds_a_compute_program_its_groups_and_its_constants(self):
        program = SourceProgram.of('module', compute='main')
        description = ComputePipelineDescription(program, constants={'SCALE': 2.0})
        assert description.program is program and dict(description.constants) == {'SCALE': 2.0}

    def test_a_program_with_no_compute_stage_is_refused(self):
        with pytest.raises(ValueError, match='compute'):
            ComputePipelineDescription(SourceProgram.of('module', 'vs', 'fs'))


class TestPipelineDescription:
    def test_the_defaults_draw_triangles_into_one_rgba8_target(self):
        pipeline = PipelineDescription(FakeProgram())
        assert pipeline.topology is PrimitiveTopology.TRIANGLE_LIST
        assert pipeline.color_formats == (TextureFormat.RGBA8_UNORM,)
        assert pipeline.depth is None
        assert pipeline.depth_format is None

    def test_a_depth_test_needs_a_depth_format(self):
        with pytest.raises(ValueError, match='depth_format'):
            PipelineDescription(FakeProgram(), depth=DepthState())
        PipelineDescription(FakeProgram(), depth=DepthState(compare=CompareFunction.LESS_EQUAL),
                            depth_format=TextureFormat.DEPTH32_FLOAT)

    def test_the_constants_are_none_unless_given(self):
        assert dict(PipelineDescription(FakeProgram()).constants) == {}
        assert dict(PipelineDescription(FakeProgram(), constants={'A': 1.0}).constants) == {'A': 1.0}

    def test_the_depth_format_is_a_depth_format(self):
        with pytest.raises(ValueError, match='depth format'):
            PipelineDescription(FakeProgram(), depth_format=TextureFormat.RGBA8_UNORM)

    def test_the_colour_formats_are_colour_formats(self):
        with pytest.raises(ValueError, match='colour format'):
            PipelineDescription(FakeProgram(), color_formats=(TextureFormat.DEPTH32_FLOAT,))

    def test_a_pipeline_with_no_target_is_refused(self):
        with pytest.raises(ValueError, match='target'):
            PipelineDescription(FakeProgram(), color_formats=())
        PipelineDescription(FakeProgram(), color_formats=(), depth_format=TextureFormat.DEPTH32_FLOAT)

    def test_binding_layouts_are_kept_in_group_order(self):
        layout = BindingLayout(0, BindingKind.UNIFORM, ShaderStages.GRAPHICS)
        pipeline = PipelineDescription(FakeProgram(), bind_groups=((layout,),))
        assert pipeline.bind_groups[0][0].kind is BindingKind.UNIFORM


class TestRenderPassDescription:
    def target(self):
        from OpenGLContext.render.device import TextureTarget

        return TextureTarget(FakeTexture())

    def test_a_colour_attachment_clears_to_opaque_black_and_stores(self):
        attachment = ColorAttachment(self.target())
        assert attachment.clear == (0.0, 0.0, 0.0, 1.0)
        assert attachment.load.name == 'CLEAR'
        assert attachment.store.name == 'STORE'

    def test_a_pass_needs_an_attachment(self):
        with pytest.raises(ValueError, match='attachment'):
            RenderPassDescription(colors=())

    def test_a_depth_only_pass_is_allowed(self):
        description = RenderPassDescription(colors=(), depth=DepthAttachment(self.target()))
        assert description.depth.clear == 1.0

    def test_a_level_names_the_size_of_the_pass(self):
        from OpenGLContext.render.device import TextureTarget

        assert TextureTarget(FakeTexture(), level=1).size == (32, 16)
        assert TextureTarget(FakeTexture(), level=9).size == (1, 1)


class TestUniformBlockLayout:
    def layout(self, *fields):
        return UniformBlockLayout.std140(fields)

    def test_scalars_pack_to_four_bytes(self):
        layout = self.layout(UniformField('a', UniformType.FLOAT), UniformField('b', UniformType.INT),
                             UniformField('c', UniformType.UINT))
        assert [layout.offset('a'), layout.offset('b'), layout.offset('c')] == [0, 4, 8]
        assert layout.size == 16

    def test_a_vec3_aligns_to_sixteen_and_a_float_fills_its_tail(self):
        layout = self.layout(UniformField('v', UniformType.VEC3), UniformField('f', UniformType.FLOAT))
        assert (layout.offset('v'), layout.offset('f'), layout.size) == (0, 12, 16)

    def test_a_vec2_aligns_to_eight(self):
        layout = self.layout(UniformField('f', UniformType.FLOAT), UniformField('v', UniformType.VEC2))
        assert (layout.offset('f'), layout.offset('v')) == (0, 8)

    def test_a_vec4_after_a_float_starts_a_new_row(self):
        layout = self.layout(UniformField('f', UniformType.FLOAT), UniformField('v', UniformType.VEC4))
        assert layout.offset('v') == 16
        assert layout.size == 32

    def test_matrices_are_columns_of_sixteen_bytes(self):
        layout = self.layout(UniformField('m3', UniformType.MAT3), UniformField('m4', UniformType.MAT4))
        assert (layout.offset('m3'), layout.offset('m4'), layout.size) == (0, 48, 112)

    def test_an_array_strides_by_sixteen(self):
        layout = self.layout(UniformField('w', UniformType.FLOAT, count=3),
                             UniformField('after', UniformType.FLOAT))
        assert layout.offset('w') == 0
        assert layout.stride('w') == 16
        assert layout.offset('after') == 48
        assert layout.size == 64

    def test_a_matrix_array_strides_by_its_size(self):
        layout = self.layout(UniformField('bones', UniformType.MAT4, count=2))
        assert layout.stride('bones') == 64
        assert layout.size == 128

    def test_the_size_rounds_up_to_sixteen(self):
        assert self.layout(UniformField('f', UniformType.FLOAT)).size == 16

    def test_an_empty_block_is_refused(self):
        with pytest.raises(ValueError, match='no fields'):
            self.layout()

    def test_a_repeated_name_is_refused(self):
        with pytest.raises(ValueError, match='twice'):
            self.layout(UniformField('a', UniformType.FLOAT), UniformField('a', UniformType.INT))

    def test_an_unknown_name_is_a_key_error(self):
        with pytest.raises(KeyError, match='nope'):
            self.layout(UniformField('a', UniformType.FLOAT)).offset('nope')

    def test_an_array_count_below_one_is_refused(self):
        with pytest.raises(ValueError, match='count'):
            UniformField('a', UniformType.FLOAT, count=0)


class TestPrimitiveMode:
    def test_each_topology_has_the_number_its_mode_names_it_by(self):
        assert {topology: topology.mode for topology in PrimitiveTopology} == {
            PrimitiveTopology.POINT_LIST: 0, PrimitiveTopology.LINE_LIST: 1,
            PrimitiveTopology.LINE_LOOP: 2, PrimitiveTopology.LINE_STRIP: 3,
            PrimitiveTopology.TRIANGLE_LIST: 4, PrimitiveTopology.TRIANGLE_STRIP: 5,
            PrimitiveTopology.TRIANGLE_FAN: 6, PrimitiveTopology.PATCH_LIST: 14}

    def test_the_mode_and_from_mode_are_inverses(self):
        assert all(PrimitiveTopology.from_mode(topology.mode) is topology for topology in PrimitiveTopology)


class TestIndexComponentType:
    def test_each_width_has_the_number_a_geometry_names_it_by(self):
        assert [(fmt, fmt.component_type) for fmt in device.IndexFormat] == [
            (device.IndexFormat.UINT16, 5123), (device.IndexFormat.UINT32, 5125)]

    def test_the_type_and_from_component_type_are_inverses(self):
        assert all(device.IndexFormat.from_component_type(fmt.component_type) is fmt
                   for fmt in device.IndexFormat)


class TestOptionalCalls:
    """What a device that does not offer a call raises where it is made."""

    @pytest.mark.parametrize('call', [
        lambda plain: device.Device.update_texture_table(plain, None, 0, {}),
        lambda plain: device.Device.create_compute_pipeline(plain, None),
        lambda plain: device.Device.generate_mipmaps(plain, None),
        lambda plain: device.Device.create_ray_scene(plain),
    ], ids=['texture table', 'compute', 'mip levels', 'ray scene'])
    def test_is_the_api_being_unavailable(self, call):
        with pytest.raises(device.DeviceUnavailable):
            call(object())
