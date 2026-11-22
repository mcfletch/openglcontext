"""The resource protocols every backend answers: the same calls on desktop GL, OpenGL ES and WebGPU.

A buffer, a texture and a sampler are made from the interface's descriptions, written, read back
and deleted with no call that names an API.  The same texels written on each API read back the same.
"""
import numpy as np
import pytest

from OpenGLContext import backends
from OpenGLContext.render import backend as render_backend
from OpenGLContext.render.device import (
    BufferUsage, CompareFunction, DeviceUnavailable, FilterMode, MipmapMode, SamplerDescription,
    TextureDescription, TextureFormat, TextureUsage, WrapMode,
)
from OpenGLContext.testing.glcontext import api_unavailable, hidden_window

USAGE = TextureUsage.SAMPLED | TextureUsage.RENDER


@pytest.fixture(params=['gl', 'gles', 'webgpu'])
def device(request):
    api = request.param
    if api == 'webgpu':
        reason = api_unavailable('webgpu')
        if reason:
            pytest.skip(reason)
        backend = backends.for_api('webgpu')
        wgpu_device = backend.create_device()
        try:
            yield backend.resources(wgpu_device)
        finally:
            wgpu_device.close()
        return
    reason = api_unavailable(api)
    if reason:
        pytest.skip(reason)
    with hidden_window('shared', size=(16, 16), api=api):
        yield render_backend.current_gl()


def texels(width, height, channels, dtype):
    values = (np.arange(width * height * channels) * 7 % 100).reshape(height, width, channels)
    return (values / 100).astype(dtype) if np.dtype(dtype).kind == 'f' else values.astype(dtype)


class TestBuffers:
    def test_a_buffer_of_data_holds_it(self, device):
        data = np.arange(16, dtype=np.float32)
        buffer = device.create_buffer(BufferUsage.VERTEX | BufferUsage.COPY_SRC, data=data)
        assert buffer.size == 64
        assert np.array_equal(np.frombuffer(buffer.read(), dtype=np.float32), data)

    def test_write_replaces_a_range(self, device):
        buffer = device.create_buffer(BufferUsage.VERTEX | BufferUsage.COPY_SRC, data=np.zeros(8, dtype=np.float32))
        buffer.write(np.array([1.0, 2.0], dtype=np.float32), offset=8)
        assert np.frombuffer(buffer.read(), dtype=np.float32).tolist() == [0, 0, 1, 2, 0, 0, 0, 0]

    def test_a_read_range_is_returned_exactly(self, device):
        buffer = device.create_buffer(BufferUsage.STORAGE | BufferUsage.COPY_SRC, size=16)
        buffer.write(bytes(range(16)))
        assert buffer.read(3, 5) == bytes(range(3, 8))

    def test_a_write_past_the_end_is_refused(self, device):
        buffer = device.create_buffer(BufferUsage.VERTEX, size=8)
        with pytest.raises(ValueError):
            buffer.write(np.zeros(4, dtype=np.float32), offset=4)

    def test_delete_is_safe_twice(self, device):
        buffer = device.create_buffer(BufferUsage.VERTEX, size=8)
        buffer.delete()
        buffer.delete()
        assert buffer.size == 8


class TestTextures:
    @pytest.mark.parametrize('format, dtype, channels', [
        (TextureFormat.R8_UNORM, np.uint8, 1),
        (TextureFormat.RG8_UNORM, np.uint8, 2),
        (TextureFormat.RGBA8_UNORM, np.uint8, 4),
        (TextureFormat.RGBA8_SRGB, np.uint8, 4),
        (TextureFormat.RGBA16_FLOAT, np.float32, 4),
        (TextureFormat.RGBA32_FLOAT, np.float32, 4),
        (TextureFormat.R32_FLOAT, np.float32, 1),
    ])
    def test_written_texels_are_read_back(self, device, format, dtype, channels):
        texture = device.create_texture(TextureDescription(6, 3, format, USAGE))
        written = texels(6, 3, channels, dtype)
        texture.write(written)
        read = texture.read(floats=True)
        expected = written.astype(np.float32) / (255.0 if dtype is np.uint8 else 1.0)
        assert read.shape == (3, 6, 4)
        assert np.allclose(read[..., :channels], expected, atol=1e-3)
        if channels < 4:
            assert np.allclose(read[..., 3], 1.0)

    def test_a_region_is_written_at_an_offset(self, device):
        texture = device.create_texture(TextureDescription(4, 4, TextureFormat.RGBA8_UNORM, USAGE))
        texture.write(np.zeros((4, 4, 4), dtype=np.uint8))
        texture.write(np.full((2, 2, 4), 255, dtype=np.uint8), x=1, y=2)
        read = texture.read(floats=False)
        assert read[2:4, 1:3].min() == 255 and read[0:2].max() == 0 and read[:, 0].max() == 0

    def test_a_mip_level_is_written_and_read(self, device):
        texture = device.create_texture(TextureDescription(4, 4, TextureFormat.RGBA8_UNORM, USAGE, mip_levels=3))
        texture.write(np.full((2, 2, 4), 9, dtype=np.uint8), level=1)
        assert (texture.read(level=1, floats=False) == 9).all()

    def test_a_cube_map_takes_a_face_at_a_time(self, device):
        texture = device.create_texture(TextureDescription(2, 2, TextureFormat.RGBA8_UNORM, USAGE, layers=6, cube=True))
        for face in range(6):
            texture.write(np.full((2, 2, 4), face * 10, dtype=np.uint8), layer=face)
        for face in range(6):
            assert (texture.read(layer=face, floats=False) == face * 10).all()

    def test_a_texture_array_takes_a_layer_at_a_time(self, device):
        texture = device.create_texture(TextureDescription(2, 2, TextureFormat.RGBA8_UNORM, USAGE, layers=3))
        for layer in range(3):
            texture.write(np.full((2, 2, 4), layer + 1, dtype=np.uint8), layer=layer)
        assert (texture.read(layer=2, floats=False) == 3).all()

    def test_texels_that_do_not_fit_are_refused(self, device):
        texture = device.create_texture(TextureDescription(2, 2, TextureFormat.RGBA8_UNORM, USAGE))
        with pytest.raises(ValueError):
            texture.write(np.zeros((2, 2, 3), dtype=np.uint8))

    def test_delete_is_safe_twice(self, device):
        texture = device.create_texture(TextureDescription(2, 2, TextureFormat.RGBA8_UNORM, USAGE))
        texture.delete()
        texture.delete()
        assert (texture.width, texture.height) == (2, 2)


class TestSamplers:
    def test_a_sampler_is_made_with_its_description(self, device):
        description = SamplerDescription(
            FilterMode.NEAREST, FilterMode.LINEAR, MipmapMode.LINEAR, WrapMode.CLAMP_TO_EDGE, WrapMode.MIRROR_REPEAT)
        assert device.create_sampler(description).description == description

    def test_a_comparison_sampler_is_made(self, device):
        assert device.create_sampler(SamplerDescription(compare=CompareFunction.LESS_EQUAL)).description.compare


class TestAcrossApis:
    """What a backend cannot do is refused in the interface's terms, and what it can is the same everywhere."""

    def test_three_channel_formats_are_refused_on_webgpu_and_made_elsewhere(self, device):
        description = TextureDescription(2, 2, TextureFormat.RGB8_UNORM, USAGE)
        if device.api == 'webgpu':
            with pytest.raises(DeviceUnavailable, match='rgb8unorm'):
                device.create_texture(description)
        else:
            texture = device.create_texture(description)
            texture.write(np.full((2, 2, 3), 77, dtype=np.uint8))
            assert (texture.read(floats=False)[..., :3] == 77).all()
