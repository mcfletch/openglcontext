"""Buffers, textures, samplers and vertex arrays made through the backends, on desktop GL and on OpenGL ES.

Each case runs on both APIs against a real offscreen context: the object is made, written,
read back and deleted through the interface alone.  The few queries that check what the driver
holds go through ``backend.resource_kit.api``, the binding the backend was given.
"""
import threading

import numpy as np
import pytest

from OpenGLContext.render import backend as render_backend
from OpenGLContext.render import resources
from OpenGLContext.render.capabilities import RenderCapabilities
from OpenGLContext.render.device import (
    BufferHint, BufferUsage, CompareFunction, FilterMode, MipmapMode, SamplerDescription, Swizzle,
    TextureDescription, TextureDimension, TextureFormat, TextureKind, TextureUsage, VertexAttribute,
    VertexFormat, VertexLayout, VertexStep, WrapMode,
)
from OpenGLContext.testing.glcontext import api_unavailable, hidden_window


@pytest.fixture(params=['gl', 'gles'])
def backend(request):
    reason = api_unavailable(request.param)
    if reason:
        pytest.skip(reason)
    with hidden_window('resources', size=(32, 32), api=request.param):
        yield render_backend.current_gl()


@pytest.fixture
def api(backend):
    """The binding module the backend draws through."""
    return backend.resource_kit.api


def first(value):
    """The first number of a query that answers an array."""
    return int(np.ravel(value)[0])


SAMPLED = TextureUsage.SAMPLED | TextureUsage.COPY_DST


def rgba(width, height, seed=1):
    return (np.arange(width * height * 4, dtype=np.uint32) * seed % 251).astype(np.uint8).reshape(height, width, 4)


class TestBuffers:
    def test_a_buffer_of_a_size_has_that_size(self, backend, api):
        buffer = backend.create_buffer(BufferUsage.VERTEX, size=64)
        assert buffer.size == 64 and api.glIsBuffer(buffer.id)

    def test_a_buffer_of_data_holds_it(self, backend):
        data = np.arange(16, dtype=np.float32)
        buffer = backend.create_buffer(BufferUsage.VERTEX, data=data)
        assert buffer.size == 64
        assert np.array_equal(np.frombuffer(buffer.read(), dtype=np.float32), data)

    def test_write_replaces_a_range_and_leaves_the_rest(self, backend):
        buffer = backend.create_buffer(BufferUsage.VERTEX, data=np.zeros(8, dtype=np.float32))
        buffer.write(np.array([1.0, 2.0], dtype=np.float32), offset=8)
        assert np.frombuffer(buffer.read(), dtype=np.float32).tolist() == [0, 0, 1, 2, 0, 0, 0, 0]

    def test_write_takes_bytes(self, backend):
        buffer = backend.create_buffer(BufferUsage.STORAGE, size=8)
        buffer.write(b'abcdefgh')
        assert buffer.read(2, 3) == b'cde'

    def test_a_write_past_the_end_is_refused(self, backend):
        buffer = backend.create_buffer(BufferUsage.VERTEX, size=8)
        with pytest.raises(ValueError, match='past the 8-byte buffer'):
            buffer.write(np.zeros(4, dtype=np.float32), offset=4)

    def test_replace_gives_new_storage_of_a_new_size(self, backend):
        buffer = backend.create_buffer(BufferUsage.VERTEX, data=np.ones(4, dtype=np.float32), hint=BufferHint.STREAM)
        buffer.replace(size=32)
        assert buffer.size == 32
        buffer.replace(np.full(2, 7.0, dtype=np.float32))
        assert buffer.size == 8 and np.frombuffer(buffer.read(), dtype=np.float32).tolist() == [7.0, 7.0]

    def test_a_read_past_the_end_is_refused(self, backend):
        buffer = backend.create_buffer(BufferUsage.VERTEX, size=8)
        with pytest.raises(ValueError):
            buffer.read(4, 8)

    def test_bind_binds_the_target_the_usage_names(self, backend, api):
        buffer = backend.create_buffer(BufferUsage.UNIFORM, size=16)
        buffer.bind()
        assert int(api.glGetIntegerv(api.GL_UNIFORM_BUFFER_BINDING)) == buffer.id
        buffer.unbind()
        assert int(api.glGetIntegerv(api.GL_UNIFORM_BUFFER_BINDING)) == 0

    def test_a_deleted_buffer_binds_nothing(self, backend, api):
        """Its name may name another buffer by now, which a bind through the old name would take over."""
        buffer = backend.create_buffer(BufferUsage.UNIFORM, size=16)
        deleted = buffer.id
        buffer.delete()
        other = backend.create_buffer(BufferUsage.UNIFORM, size=16)
        other.bind()
        assert int(api.glGetIntegerv(api.GL_UNIFORM_BUFFER_BINDING)) == other.id
        buffer.bind()
        assert int(api.glGetIntegerv(api.GL_UNIFORM_BUFFER_BINDING)) == 0, 'the deleted name %d was bound' % deleted

    def test_a_buffer_name_is_bound_to_a_binding_point_without_an_object(self, backend, api):
        buffer = backend.create_buffer(BufferUsage.UNIFORM, size=64)
        backend.bind_buffer_base(BufferUsage.UNIFORM, 2, buffer.id)
        assert int(api.glGetIntegerv(api.GL_UNIFORM_BUFFER_BINDING)) == buffer.id

    def test_bind_base_and_a_range_bind_a_uniform_point(self, backend, api):
        buffer = backend.create_buffer(BufferUsage.UNIFORM, size=512)
        buffer.bind_base(3)
        assert int(api.glGetIntegerv(api.GL_UNIFORM_BUFFER_BINDING)) == buffer.id
        buffer.bind_base(3, offset=256, size=64)
        assert int(api.glGetIntegerv(api.GL_UNIFORM_BUFFER_BINDING)) == buffer.id

    def test_a_buffer_of_several_usages_binds_by_the_first_and_to_points_by_its_storage(self, backend, api):
        if not RenderCapabilities.detect().has('indirect_draw') or not RenderCapabilities.detect().has('storage_buffers'):
            pytest.skip('no indirect draws or storage buffers on this context')
        buffer = backend.create_buffer(BufferUsage.STORAGE | BufferUsage.INDIRECT, size=64)
        buffer.bind()
        assert int(api.glGetIntegerv(api.GL_DRAW_INDIRECT_BUFFER_BINDING)) == buffer.id
        buffer.bind_base(2)
        assert int(api.glGetIntegerv(api.GL_SHADER_STORAGE_BUFFER_BINDING)) == buffer.id

    def test_a_buffer_with_no_binding_points_refuses_bind_base(self, backend):
        buffer = backend.create_buffer(BufferUsage.VERTEX, size=64)
        with pytest.raises(ValueError, match='no binding points'):
            buffer.bind_base(0)

    def test_a_write_leaves_the_vertex_array_that_is_bound_alone(self, backend, api):
        vao = backend.create_vertex_array()
        index = backend.create_buffer(BufferUsage.INDEX, data=np.arange(4, dtype=np.uint32))
        vao.set_index_buffer(index)
        other = backend.create_buffer(BufferUsage.INDEX, data=np.arange(4, dtype=np.uint32))
        other.write(np.zeros(1, dtype=np.uint32))
        assert int(api.glGetIntegerv(api.GL_ELEMENT_ARRAY_BUFFER_BINDING)) == index.id
        vao.unbind()

    def test_delete_frees_the_name_and_is_safe_twice(self, backend, api):
        buffer = backend.create_buffer(BufferUsage.VERTEX, size=8)
        name = buffer.id
        buffer.delete()
        buffer.delete()
        assert buffer.id == 0 and not api.glIsBuffer(name)

    def test_names_are_deleted_without_an_object(self, backend, api):
        names = [backend.create_buffer(BufferUsage.VERTEX, size=4).id for _ in range(3)]
        backend.delete_buffers(names)
        assert not any(api.glIsBuffer(name) for name in names)

    def test_the_module_function_makes_a_buffer_on_the_current_backend(self, backend):
        buffer = resources.create_buffer(BufferUsage.VERTEX, data=b'\x01\x02\x03\x04')
        assert buffer.read() == b'\x01\x02\x03\x04'


class TestTextures:
    def test_a_texture_of_a_description_holds_every_level(self, backend, api):
        texture = backend.create_texture(
            TextureDescription(8, 4, TextureFormat.RGBA8_UNORM, SAMPLED, mip_levels=4))
        texture.bind()
        widths = [int(api.glGetTexLevelParameteriv(api.GL_TEXTURE_2D, level, api.GL_TEXTURE_WIDTH))
                  for level in range(4)]
        assert widths == [8, 4, 2, 1] and texture.kind is TextureKind.TEXTURE_2D

    @pytest.mark.parametrize('format, dtype, channels', [
        (TextureFormat.R8_UNORM, np.uint8, 1),
        (TextureFormat.RG8_UNORM, np.uint8, 2),
        (TextureFormat.RGB8_UNORM, np.uint8, 3),
        (TextureFormat.RGBA8_UNORM, np.uint8, 4),
        (TextureFormat.RGBA16_FLOAT, np.float32, 4),
        (TextureFormat.RGBA32_FLOAT, np.float32, 4),
        (TextureFormat.R32_FLOAT, np.float32, 1),
    ])
    def test_written_texels_are_read_back(self, backend, format, dtype, channels):
        texture = backend.create_texture(TextureDescription(5, 3, format, SAMPLED | TextureUsage.RENDER))
        texels = (np.arange(15 * channels).reshape(3, 5, channels) % 100).astype(dtype)
        if dtype is np.float32:
            texels = texels / 100
        texture.write(texels)
        read = texture.read(floats=True)
        assert read.shape == (3, 5, 4)
        expected = texels.astype(np.float32) / (255.0 if dtype is np.uint8 else 1.0)
        assert np.allclose(read[..., :channels], expected, atol=1e-3)

    def test_a_region_is_written_at_an_offset(self, backend):
        texture = backend.create_texture(TextureDescription(4, 4, TextureFormat.RGBA8_UNORM, SAMPLED | TextureUsage.RENDER))
        texture.write(np.zeros((4, 4, 4), dtype=np.uint8))
        texture.write(np.full((2, 2, 4), 255, dtype=np.uint8), x=1, y=2)
        read = texture.read(floats=False)
        assert read[2:4, 1:3].min() == 255 and read[0:2].max() == 0 and read[:, 0].max() == 0

    def test_a_mip_level_is_written_and_read(self, backend):
        texture = backend.create_texture(
            TextureDescription(4, 4, TextureFormat.RGBA8_UNORM, SAMPLED | TextureUsage.RENDER, mip_levels=3))
        texture.write(np.full((2, 2, 4), 9, dtype=np.uint8), level=1)
        assert (texture.read(level=1, floats=False) == 9).all()

    def test_texels_that_do_not_fit_the_format_are_refused(self, backend):
        texture = backend.create_texture(TextureDescription(2, 2, TextureFormat.RGBA8_UNORM, SAMPLED))
        with pytest.raises(ValueError, match='4 channels'):
            texture.write(np.zeros((2, 2, 3), dtype=np.uint8))
        with pytest.raises(ValueError, match='pixel type'):
            texture.write(np.zeros((2, 2, 4), dtype=np.int64))

    def test_a_cube_map_takes_a_face_at_a_time(self, backend):
        texture = backend.create_texture(
            TextureDescription(2, 2, TextureFormat.RGBA8_UNORM, SAMPLED | TextureUsage.RENDER, layers=6, cube=True))
        assert texture.kind is TextureKind.CUBE
        for face in range(6):
            texture.write(np.full((2, 2, 4), face * 10, dtype=np.uint8), layer=face)
        for face in range(6):
            assert (texture.read(layer=face, floats=False) == face * 10).all()

    def test_a_texture_array_takes_a_layer_at_a_time(self, backend):
        texture = backend.create_texture(
            TextureDescription(2, 2, TextureFormat.RGBA8_UNORM, SAMPLED | TextureUsage.RENDER, layers=3))
        assert texture.kind is TextureKind.TEXTURE_2D_ARRAY
        for layer in range(3):
            texture.write(np.full((2, 2, 4), layer + 1, dtype=np.uint8), layer=layer)
        assert (texture.read(layer=2, floats=False) == 3).all()

    def test_a_cube_map_array_has_its_own_kind(self, backend):
        if not RenderCapabilities.detect().has('cube_map_array'):
            pytest.skip('no cube map arrays on this context')
        texture = backend.create_texture(TextureDescription(
            2, 2, TextureFormat.RGBA8_UNORM, SAMPLED, layers=12, cube=True, array=True))
        assert texture.kind is TextureKind.CUBE_ARRAY

    def test_a_volume_is_written_by_slices(self, backend, api):
        texture = backend.create_texture(TextureDescription(
            2, 2, TextureFormat.RGBA8_UNORM, SAMPLED, dimension=TextureDimension.D3, depth=3))
        assert texture.kind is TextureKind.TEXTURE_3D
        texture.write(np.full((3, 2, 2, 4), 5, dtype=np.uint8))
        texture.bind()
        assert int(api.glGetTexLevelParameteriv(api.GL_TEXTURE_3D, 0, api.GL_TEXTURE_DEPTH)) == 3

    def test_a_depth_texture_is_made(self, backend):
        texture = backend.create_texture(TextureDescription(
            4, 4, TextureFormat.DEPTH24, TextureUsage.SAMPLED | TextureUsage.RENDER))
        assert texture.format is TextureFormat.DEPTH24 and texture.id

    def test_specify_defines_a_level_from_an_array(self, backend):
        texture = backend.new_texture()
        texels = rgba(4, 2)
        texture.specify(4, 2, TextureFormat.RGBA8_UNORM, texels)
        texture.set_sampling(SamplerDescription(FilterMode.NEAREST, FilterMode.NEAREST))
        assert (texture.width, texture.height, texture.mip_levels) == (4, 2, 1)
        assert np.array_equal(texture.read(floats=False), texels)

    def test_specify_with_no_texels_makes_a_level_of_undefined_contents(self, backend):
        texture = backend.new_texture()
        texture.specify(8, 8, TextureFormat.RGBA16_FLOAT)
        assert (texture.width, texture.height) == (8, 8)

    def test_a_cube_map_is_specified_a_face_at_a_time(self, backend):
        texture = backend.new_texture(TextureKind.CUBE)
        for face in range(6):
            texture.specify(2, 2, TextureFormat.RGBA8_UNORM, np.full((2, 2, 4), face + 1, dtype=np.uint8), layer=face)
        assert (texture.read(layer=4, floats=False) == 5).all()

    def test_an_array_texture_is_specified_whole(self, backend):
        texture = backend.new_texture(TextureKind.TEXTURE_2D_ARRAY)
        texels = np.stack([np.full((2, 2, 4), i + 1, dtype=np.uint8) for i in range(3)])
        texture.specify(2, 2, TextureFormat.RGBA8_UNORM, texels, depth=3)
        assert texture.layers == 3 and (texture.read(layer=1, floats=False) == 2).all()

    def test_generate_mipmaps_fills_the_chain(self, backend, api):
        texture = backend.create_texture(
            TextureDescription(8, 8, TextureFormat.RGBA8_UNORM, SAMPLED | TextureUsage.RENDER, mip_levels=4))
        texture.write(np.full((8, 8, 4), 200, dtype=np.uint8))
        texture.generate_mipmaps()
        assert (texture.read(level=3, floats=False) == 200).all()

    def test_try_generate_mipmaps_says_whether_the_chain_was_made(self, backend, monkeypatch):
        made = backend.create_texture(TextureDescription(8, 8, TextureFormat.RGBA8_UNORM, SAMPLED, mip_levels=4))
        assert made.try_generate_mipmaps() is True

        def refused(self):
            raise backend.resource_kit.api_error('the format has no chain to make')

        monkeypatch.setattr(type(made), 'generate_mipmaps', refused)
        assert made.try_generate_mipmaps() is False

    def test_sampling_is_set_on_the_texture(self, backend, api):
        texture = backend.new_texture()
        texture.specify(2, 2, TextureFormat.RGBA8_UNORM)
        texture.set_sampling(SamplerDescription(
            FilterMode.NEAREST, FilterMode.LINEAR, MipmapMode.NEAREST, WrapMode.CLAMP_TO_EDGE, WrapMode.MIRROR_REPEAT))

        def query(name):
            return int(api.glGetTexParameteriv(api.GL_TEXTURE_2D, name))

        assert query(api.GL_TEXTURE_MIN_FILTER) == api.GL_LINEAR_MIPMAP_NEAREST
        assert query(api.GL_TEXTURE_MAG_FILTER) == api.GL_NEAREST
        assert query(api.GL_TEXTURE_WRAP_S) == api.GL_CLAMP_TO_EDGE
        assert query(api.GL_TEXTURE_WRAP_T) == api.GL_MIRRORED_REPEAT

    def test_a_comparison_sampling_is_set(self, backend, api):
        texture = backend.create_texture(TextureDescription(
            2, 2, TextureFormat.DEPTH24, TextureUsage.SAMPLED | TextureUsage.RENDER))
        texture.set_sampling(SamplerDescription(compare=CompareFunction.LESS_EQUAL))
        mode = int(api.glGetTexParameteriv(api.GL_TEXTURE_2D, api.GL_TEXTURE_COMPARE_MODE))
        assert mode == api.GL_COMPARE_REF_TO_TEXTURE

    def test_a_border_colour_is_set_on_a_texture_and_on_a_sampler(self, backend, api):
        description = SamplerDescription(wrap_s=WrapMode.CLAMP_TO_BORDER, wrap_t=WrapMode.CLAMP_TO_BORDER,
                                         border_color=(1.0, 0.5, 0.25, 1.0))
        texture = backend.create_texture(TextureDescription(2, 2, TextureFormat.RGBA8_UNORM, SAMPLED))
        texture.set_sampling(description)
        assert np.allclose(np.ravel(api.glGetTexParameterfv(api.GL_TEXTURE_2D, api.GL_TEXTURE_BORDER_COLOR)),
                           [1.0, 0.5, 0.25, 1.0])
        sampler = backend.create_sampler(description)
        assert np.allclose(np.ravel(api.glGetSamplerParameterfv(sampler.id, api.GL_TEXTURE_BORDER_COLOR)),
                           [1.0, 0.5, 0.25, 1.0])

    def test_a_sampler_limits_the_levels_read(self, backend, api):
        texture = backend.create_texture(
            TextureDescription(8, 8, TextureFormat.RGBA8_UNORM, SAMPLED, mip_levels=4))
        texture.set_sampling(SamplerDescription(mip_levels=2))
        assert int(api.glGetTexParameteriv(api.GL_TEXTURE_2D, api.GL_TEXTURE_MAX_LEVEL)) == 1

    def test_a_swizzle_is_set(self, backend, api):
        texture = backend.new_texture()
        texture.specify(1, 1, TextureFormat.R8_UNORM, np.array([[[255]]], dtype=np.uint8))
        texture.set_swizzle(Swizzle.RED, Swizzle.RED, Swizzle.RED, Swizzle.ONE)
        assert int(api.glGetTexParameteriv(api.GL_TEXTURE_2D, api.GL_TEXTURE_SWIZZLE_A)) == api.GL_ONE

    def test_a_mip_range_is_set(self, backend, api):
        texture = backend.create_texture(
            TextureDescription(8, 8, TextureFormat.RGBA8_UNORM, SAMPLED, mip_levels=4))
        texture.set_mip_range(1, 2)
        assert int(api.glGetTexParameteriv(api.GL_TEXTURE_2D, api.GL_TEXTURE_BASE_LEVEL)) == 1
        assert int(api.glGetTexParameteriv(api.GL_TEXTURE_2D, api.GL_TEXTURE_MAX_LEVEL)) == 2

    def test_bind_makes_it_the_texture_of_a_unit_and_unbind_clears_it(self, backend, api):
        texture = backend.create_texture(TextureDescription(2, 2, TextureFormat.RGBA8_UNORM, SAMPLED))
        texture.bind(3)
        assert int(api.glGetIntegerv(api.GL_ACTIVE_TEXTURE)) == api.GL_TEXTURE0 + 3
        assert int(api.glGetIntegerv(api.GL_TEXTURE_BINDING_2D)) == texture.id
        texture.unbind(3)
        assert int(api.glGetIntegerv(api.GL_TEXTURE_BINDING_2D)) == 0
        api.glActiveTexture(api.GL_TEXTURE0)

    def test_a_texture_is_bound_by_name_to_a_unit(self, backend, api):
        texture = backend.create_texture(TextureDescription(2, 2, TextureFormat.RGBA8_UNORM, SAMPLED))
        backend.bind_texture(TextureKind.TEXTURE_2D, texture.id, 5)
        assert int(api.glGetIntegerv(api.GL_ACTIVE_TEXTURE)) == api.GL_TEXTURE0 + 5
        assert int(api.glGetIntegerv(api.GL_TEXTURE_BINDING_2D)) == texture.id
        backend.bind_texture(TextureKind.TEXTURE_2D, 0)
        assert int(api.glGetIntegerv(api.GL_TEXTURE_BINDING_2D)) == 0
        backend.select_texture_unit(0)
        assert int(api.glGetIntegerv(api.GL_ACTIVE_TEXTURE)) == api.GL_TEXTURE0

    def test_the_active_unit_and_the_bound_texture_are_asked(self, backend):
        texture = backend.create_texture(TextureDescription(2, 2, TextureFormat.RGBA8_UNORM, SAMPLED))
        texture.bind(4)
        assert backend.active_texture_unit() == 4
        assert backend.bound_texture(TextureKind.TEXTURE_2D) == texture.id
        assert backend.bound_texture(TextureKind.CUBE) == 0
        backend.select_texture_unit(0)
        assert backend.active_texture_unit() == 0

    def test_the_size_of_a_level_is_asked_by_name(self, backend):
        texture = backend.create_texture(TextureDescription(8, 4, TextureFormat.RGBA8_UNORM, SAMPLED, mip_levels=3))
        assert backend.texture_level_size(TextureKind.TEXTURE_2D, texture.id) == (8, 4)
        assert backend.texture_level_size(TextureKind.TEXTURE_2D, texture.id, 1) == (4, 2)
        assert backend.bound_texture(TextureKind.TEXTURE_2D) == 0

    def test_texels_are_copied_between_textures_on_the_gpu(self, backend):
        description = TextureDescription(4, 4, TextureFormat.RGBA8_UNORM, SAMPLED | TextureUsage.RENDER)
        source, destination = backend.create_texture(description), backend.create_texture(description)
        source.write(np.full((4, 4, 4), 77, dtype=np.uint8))
        source.copy_to(destination, 4, 4)
        assert (destination.read(floats=False) == 77).all()

    def test_pixels_are_copied_from_the_framebuffer(self, backend, api):
        api.glClearColor(1.0, 0.0, 0.0, 1.0)
        api.glClear(api.GL_COLOR_BUFFER_BIT)
        texture = backend.create_texture(
            TextureDescription(4, 4, TextureFormat.RGBA8_UNORM, SAMPLED | TextureUsage.RENDER))
        texture.copy_from_framebuffer(0, 0, 4, 4)
        read = texture.read(floats=False)
        assert read[..., 0].min() == 255 and read[..., 1].max() == 0

    def test_a_compressed_level_is_specified_and_written(self, backend, api):
        etc2_rgb8 = 0x9274
        texture = backend.new_texture()
        texture.specify_compressed(8, 4, etc2_rgb8, np.zeros(16, dtype=np.uint8))
        texture.write_compressed(4, 4, etc2_rgb8, np.zeros(8, dtype=np.uint8), x=4)
        assert int(api.glGetTexLevelParameteriv(api.GL_TEXTURE_2D, 0, api.GL_TEXTURE_INTERNAL_FORMAT)) == etc2_rgb8
        assert (texture.width, texture.mip_levels) == (8, 1)

    def test_a_buffer_is_viewed_as_a_texel_buffer(self, backend):
        if not RenderCapabilities.detect().has('texture_buffer'):
            pytest.skip('no texel buffers on this context')
        buffer = backend.create_buffer(BufferUsage.TEXEL, data=np.arange(4, dtype=np.float32))
        texture = backend.new_texture(TextureKind.TEXEL_BUFFER)
        texture.attach_buffer(buffer, TextureFormat.R32_FLOAT)
        assert texture.format is TextureFormat.R32_FLOAT

    def test_an_adopted_name_is_a_texture_object_over_the_same_texture(self, backend, api):
        made = backend.create_texture(TextureDescription(2, 2, TextureFormat.RGBA8_UNORM, SAMPLED | TextureUsage.RENDER))
        adopted = resources.adopt_texture(made.id)
        adopted.format = made.format
        adopted.width = adopted.height = 2
        adopted.write(np.full((2, 2, 4), 42, dtype=np.uint8))
        assert (made.read(floats=False) == 42).all()
        adopted.delete()
        assert not api.glIsTexture(made.id)

    def test_delete_frees_the_name_and_is_safe_twice(self, backend, api):
        texture = backend.new_texture()
        name = texture.id
        texture.delete()
        texture.delete()
        assert texture.id == 0 and not api.glIsTexture(name)

    def test_the_context_reports_that_it_copies_images(self, backend):
        assert backend.supports_image_copy() is True

    def test_the_deleter_callback_deletes_the_name(self, backend, api):
        texture = backend.new_texture()
        texture.bind()
        name = texture.id
        backend.texture_deleter(name)(None)
        assert not api.glIsTexture(name)


class TestSamplers:
    def test_a_sampler_has_its_filters_and_wraps(self, backend, api):
        sampler = backend.create_sampler(SamplerDescription(
            FilterMode.NEAREST, FilterMode.LINEAR, MipmapMode.LINEAR, WrapMode.CLAMP_TO_EDGE))

        def query(name):
            return int(api.glGetSamplerParameteriv(sampler.id, name))

        assert query(api.GL_TEXTURE_MIN_FILTER) == api.GL_LINEAR_MIPMAP_LINEAR
        assert query(api.GL_TEXTURE_MAG_FILTER) == api.GL_NEAREST
        assert query(api.GL_TEXTURE_WRAP_S) == api.GL_CLAMP_TO_EDGE
        assert query(api.GL_TEXTURE_WRAP_T) == api.GL_REPEAT

    def test_a_comparison_sampler_compares(self, backend, api):
        sampler = backend.create_sampler(SamplerDescription(compare=CompareFunction.GREATER))
        assert int(api.glGetSamplerParameteriv(sampler.id, api.GL_TEXTURE_COMPARE_FUNC)) == api.GL_GREATER

    def test_bind_binds_it_to_a_unit(self, backend, api):
        sampler = backend.create_sampler(SamplerDescription())
        sampler.bind(2)
        api.glActiveTexture(api.GL_TEXTURE0 + 2)
        assert int(api.glGetIntegerv(api.GL_SAMPLER_BINDING)) == sampler.id
        api.glActiveTexture(api.GL_TEXTURE0)

    def test_delete_is_safe_twice(self, backend, api):
        sampler = backend.create_sampler(SamplerDescription())
        name = sampler.id
        sampler.delete()
        sampler.delete()
        assert sampler.id == 0 and not api.glIsSampler(name)


class TestVertexArrays:
    def attribute_state(self, api, location):
        return (first(api.glGetVertexAttribiv(location, api.GL_VERTEX_ATTRIB_ARRAY_ENABLED)),
                first(api.glGetVertexAttribiv(location, api.GL_VERTEX_ATTRIB_ARRAY_BUFFER_BINDING)),
                first(api.glGetVertexAttribiv(location, api.GL_VERTEX_ATTRIB_ARRAY_DIVISOR)))

    def test_an_attribute_is_enabled_from_its_buffer(self, backend, api):
        vao = backend.create_vertex_array()
        buffer = backend.create_buffer(BufferUsage.VERTEX, size=96)
        vao.attribute(2, buffer, VertexFormat.FLOAT32X3, stride=12)
        assert self.attribute_state(api, 2) == (1, buffer.id, 0)
        assert first(api.glGetVertexAttribiv(2, api.GL_VERTEX_ATTRIB_ARRAY_SIZE)) == 3
        vao.unbind()

    def test_an_attribute_is_fed_from_an_array_buffer_made_on_first_use(self, backend, api):
        vao = backend.create_vertex_array()
        held = backend.array_buffer(np.arange(12, dtype=np.float32))
        vao.attribute(2, held, VertexFormat.FLOAT32X3, stride=12)
        state = self.attribute_state(api, 2)
        assert state[0] == 1 and state[1] != 0 and held.copied
        vao.unbind()

    def test_an_instanced_attribute_has_a_divisor(self, backend, api):
        vao = backend.create_vertex_array()
        buffer = backend.create_buffer(BufferUsage.VERTEX, size=64)
        vao.attribute(5, buffer, VertexFormat.FLOAT32X4, stride=16, divisor=1)
        assert self.attribute_state(api, 5) == (1, buffer.id, 1)
        vao.set_divisor(5, 3)
        assert self.attribute_state(api, 5)[2] == 3
        vao.unbind()

    def test_an_integer_attribute_is_read_as_integers(self, backend, api):
        vao = backend.create_vertex_array()
        buffer = backend.create_buffer(BufferUsage.VERTEX, size=16)
        vao.attribute(1, buffer, VertexFormat.UINT32, stride=4)
        assert first(api.glGetVertexAttribiv(1, api.GL_VERTEX_ATTRIB_ARRAY_INTEGER)) == 1
        vao.unbind()

    def test_a_normalised_attribute_is_normalised(self, backend, api):
        vao = backend.create_vertex_array()
        buffer = backend.create_buffer(BufferUsage.VERTEX, size=16)
        vao.attribute(4, buffer, VertexFormat.UNORM8X4, stride=4)
        assert first(api.glGetVertexAttribiv(4, api.GL_VERTEX_ATTRIB_ARRAY_NORMALIZED)) == 1
        vao.unbind()

    def test_a_layout_feeds_every_attribute_from_one_buffer(self, backend, api):
        vao = backend.create_vertex_array()
        buffer = backend.create_buffer(BufferUsage.VERTEX, size=320)
        layout = VertexLayout(20, (VertexAttribute(VertexFormat.FLOAT32X3, 0, 2), VertexAttribute(VertexFormat.FLOAT32X2, 12, 0)),
                              VertexStep.INSTANCE)
        vao.layout(buffer, layout)
        assert self.attribute_state(api, 2) == (1, buffer.id, 1)
        assert self.attribute_state(api, 0) == (1, buffer.id, 1)
        assert first(api.glGetVertexAttribiv(0, api.GL_VERTEX_ATTRIB_ARRAY_STRIDE)) == 20
        vao.unbind()

    def test_the_divisor_of_the_bound_array_is_set_without_its_object(self, backend, api):
        vao = backend.create_vertex_array()
        buffer = backend.create_buffer(BufferUsage.VERTEX, size=64)
        vao.attribute(5, buffer, VertexFormat.FLOAT32X4, stride=16, divisor=1)
        vao.bind()
        resources.set_bound_attribute_divisor(5, 4)
        assert self.attribute_state(api, 5)[2] == 4
        vao.unbind()

    def test_a_constant_attribute_is_the_value_of_an_input_with_no_buffer(self, backend, api):
        vao = backend.create_vertex_array()
        vao.bind()
        resources.set_constant_attribute(3, (0.25, 0.5, 0.75))
        assert np.allclose(np.ravel(api.glGetVertexAttribfv(3, api.GL_CURRENT_VERTEX_ATTRIB)), (0.25, 0.5, 0.75, 1.0))
        resources.set_constant_attribute(3, (1.0,))
        assert np.ravel(api.glGetVertexAttribfv(3, api.GL_CURRENT_VERTEX_ATTRIB))[0] == 1.0
        vao.unbind()

    def test_an_attribute_can_be_disabled(self, backend, api):
        vao = backend.create_vertex_array()
        buffer = backend.create_buffer(BufferUsage.VERTEX, size=48)
        vao.attribute(2, buffer, VertexFormat.FLOAT32X3)
        vao.disable(2)
        assert self.attribute_state(api, 2)[0] == 0
        vao.unbind()

    def test_the_index_buffer_belongs_to_the_array(self, backend, api):
        vao = backend.create_vertex_array()
        index = backend.create_buffer(BufferUsage.INDEX, data=np.arange(3, dtype=np.uint32))
        vao.set_index_buffer(index)
        vao.unbind()
        assert int(api.glGetIntegerv(api.GL_ELEMENT_ARRAY_BUFFER_BINDING)) == 0
        vao.bind()
        assert int(api.glGetIntegerv(api.GL_ELEMENT_ARRAY_BUFFER_BINDING)) == index.id
        vao.unbind()

    def test_unbind_binds_none_and_the_module_function_does_the_same(self, backend, api):
        vao = backend.create_vertex_array()
        vao.bind()
        assert int(api.glGetIntegerv(api.GL_VERTEX_ARRAY_BINDING)) == vao.id
        resources.unbind_vertex_array()
        assert int(api.glGetIntegerv(api.GL_VERTEX_ARRAY_BINDING)) == 0

    def test_delete_is_safe_twice(self, backend, api):
        vao = backend.create_vertex_array()
        name = vao.id
        vao.delete()
        vao.delete()
        assert vao.id == 0 and not api.glIsVertexArray(name)

    def test_names_are_deleted_without_an_object(self, backend, api):
        names = [backend.create_vertex_array().id for _ in range(2)]
        backend.delete_vertex_arrays(names)
        assert not any(api.glIsVertexArray(name) for name in names)


@pytest.mark.usefixtures('desktop_gl')
class TestAcrossThreadsAndContexts:
    def test_finish_returns_with_a_context_current(self, backend):
        assert backend.finish() is None
        assert resources.finish() is None

    def test_a_buffer_made_on_the_shared_context_of_the_upload_thread_is_read_on_the_render_thread(self):
        pytest.importorskip('OpenGL.EGL', exc_type=ImportError)
        from OpenGL.EGL.devices import devices

        from OpenGLContext import eglcontext
        from OpenGLContext.gpuupload import UploadThread

        if not devices():
            pytest.skip('no EGL device on this machine to make a context on')
        context = eglcontext.EGLContext(size=(16, 16))
        shared = context.windowsystem.sharedContext()
        uploads = UploadThread(shared, parent=context.windowsystem.glHandle(), activation=context.activation)
        try:
            data = np.arange(256, dtype=np.float32)
            seen = []

            def make():
                seen.append(render_backend.current_gl().api)
                return resources.create_buffer(BufferUsage.VERTEX, data=data)

            buffer = uploads.run(make)
            context.setCurrent()
            try:
                assert np.array_equal(np.frombuffer(buffer.read(), dtype=np.float32), data)
                assert seen == [context.backend.api] and threading.current_thread().name != 'gl-upload'
                buffer.delete()
            finally:
                context.unsetCurrent()
        finally:
            uploads.close()
            context.close()


class TestArrayBuffers:
    def test_no_buffer_is_made_until_it_is_bound(self, backend, api):
        buffer = backend.array_buffer(np.arange(4, dtype=np.float32))
        assert buffer.size == 16 and not buffer.copied
        buffer.bind()
        assert buffer.copied
        buffer.unbind()

    def test_the_array_is_in_the_buffer_once_bound(self, backend, api):
        data = np.arange(8, dtype=np.float32)
        buffer = backend.array_buffer(data)
        buffer.bind()
        raw = backend.read_buffer(api.GL_ARRAY_BUFFER, 0, 32)
        buffer.unbind()
        assert np.array_equal(np.frombuffer(raw, dtype=np.float32), data)

    def test_an_index_usage_binds_the_element_target(self, backend, api):
        buffer = backend.array_buffer(np.arange(3, dtype=np.uint32), BufferUsage.INDEX)
        vao = backend.create_vertex_array()
        vao.bind()
        buffer.bind()
        assert int(api.glGetIntegerv(api.GL_ELEMENT_ARRAY_BUFFER_BINDING)) != 0
        vao.unbind()

    def test_update_writes_the_same_size_in_place_and_resizes_otherwise(self, backend, api):
        buffer = backend.array_buffer(np.zeros(4, dtype=np.float32), hint=BufferHint.DYNAMIC)
        buffer.bind()
        buffer.update(np.full(4, 2.0, dtype=np.float32))
        assert np.frombuffer(backend.read_buffer(api.GL_ARRAY_BUFFER, 0, 16), dtype=np.float32).tolist() == [2.0] * 4
        buffer.update(np.full(8, 3.0, dtype=np.float32))
        assert buffer.size == 32
        assert np.frombuffer(backend.read_buffer(api.GL_ARRAY_BUFFER, 0, 32), dtype=np.float32).tolist() == [3.0] * 8
        buffer.unbind()

    def test_buffers_are_available_where_there_is_a_context(self, backend):
        assert backend.array_buffers_available() is True
        assert resources.array_buffers_available() is True
        assert resources.array_buffer(b'\0\0\0\0').size == 4


class TestVertexArraysOverArrayBuffers:
    def test_an_attribute_and_the_indices_are_taken_from_array_buffers(self, backend, api):
        vao = backend.create_vertex_array()
        vertices = backend.array_buffer(np.zeros(12, dtype=np.float32))
        indices = backend.array_buffer(np.arange(3, dtype=np.uint32), BufferUsage.INDEX)
        vao.attribute(2, vertices, VertexFormat.FLOAT32X3, 12)
        vao.set_index_buffer(indices)
        vao.unbind()
        vertices.unbind()
        vao.bind()
        assert int(api.glGetIntegerv(api.GL_ELEMENT_ARRAY_BUFFER_BINDING)) != 0
        assert first(api.glGetVertexAttribiv(2, api.GL_VERTEX_ATTRIB_ARRAY_ENABLED)) == 1
        vao.unbind()


class TestBoundAttributes:
    def test_an_attribute_is_pointed_at_the_bound_buffer_and_disabled(self, backend, api):
        vao = backend.create_vertex_array()
        buffer = backend.create_buffer(BufferUsage.VERTEX, size=96)
        vao.bind()
        buffer.bind()
        backend.point_attribute(3, VertexFormat.FLOAT32X2, 8, 0, divisor=1)
        assert first(api.glGetVertexAttribiv(3, api.GL_VERTEX_ATTRIB_ARRAY_ENABLED)) == 1
        assert first(api.glGetVertexAttribiv(3, api.GL_VERTEX_ATTRIB_ARRAY_BUFFER_BINDING)) == buffer.id
        assert first(api.glGetVertexAttribiv(3, api.GL_VERTEX_ATTRIB_ARRAY_DIVISOR)) == 1
        backend.disable_attribute(3)
        assert first(api.glGetVertexAttribiv(3, api.GL_VERTEX_ATTRIB_ARRAY_ENABLED)) == 0
        vao.unbind()

    def test_unbind_buffer_binds_none_to_the_usages_target(self, backend, api):
        buffer = backend.create_buffer(BufferUsage.VERTEX, size=8)
        buffer.bind()
        backend.unbind_buffer(BufferUsage.VERTEX)
        assert int(api.glGetIntegerv(api.GL_ARRAY_BUFFER_BINDING)) == 0
        resources.unbind_buffer(BufferUsage.VERTEX)

    def test_a_texel_buffer_is_attached_from_an_array_buffer(self, backend):
        if not RenderCapabilities.detect().has('texture_buffer'):
            pytest.skip('no texel buffers on this context')
        buffer = backend.array_buffer(np.arange(4, dtype=np.float32), BufferUsage.TEXEL)
        texture = backend.new_texture(TextureKind.TEXEL_BUFFER)
        texture.attach_buffer(buffer, TextureFormat.R32_FLOAT)
        assert texture.format is TextureFormat.R32_FLOAT

    def test_a_transform_feedback_buffer_binds_its_own_target(self, backend, api):
        buffer = backend.create_buffer(BufferUsage.TRANSFORM_FEEDBACK, size=16)
        buffer.bind()
        assert int(api.glGetIntegerv(api.GL_TRANSFORM_FEEDBACK_BUFFER_BINDING)) == buffer.id
        buffer.unbind()
