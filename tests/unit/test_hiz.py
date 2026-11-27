"""The nearest-depth pyramid is the NumPy minimum of the footprint each texel covers (GL)."""
import numpy as np
import pytest
from OpenGL import GL

from OpenGLContext.passes.hiz import HiZ, level_count
from OpenGLContext.render import resources
from OpenGLContext.render.device import FilterMode, MipmapMode, SamplerDescription, TextureDescription, TextureFormat, TextureUsage, WrapMode
from OpenGLContext.testing.glcontext import gl_available, hidden_window


@pytest.fixture(scope='module')
def window():
    if not gl_available():
        pytest.skip('no GL context can be made here')
    with hidden_window('hierarchical depth', size=(64, 64)):
        yield


def depth_texture(values):
    height, width = values.shape
    texture = resources.create_texture(TextureDescription(
        width, height, TextureFormat.DEPTH32_FLOAT, TextureUsage.SAMPLED | TextureUsage.RENDER))
    texture.set_sampling(SamplerDescription(FilterMode.NEAREST, FilterMode.NEAREST, MipmapMode.NONE,
                                            WrapMode.CLAMP_TO_EDGE, WrapMode.CLAMP_TO_EDGE))
    texture.write(values.astype('f4')[..., None])
    return texture


def level_image(texture, level):
    GL.glBindTexture(GL.GL_TEXTURE_2D, texture.id)
    width = GL.glGetTexLevelParameteriv(GL.GL_TEXTURE_2D, level, GL.GL_TEXTURE_WIDTH)
    height = GL.glGetTexLevelParameteriv(GL.GL_TEXTURE_2D, level, GL.GL_TEXTURE_HEIGHT)
    raw = GL.glGetTexImage(GL.GL_TEXTURE_2D, level, GL.GL_RED, GL.GL_FLOAT)
    GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
    return np.frombuffer(raw, dtype='f4').reshape(height, width).astype('d')


def reference(values, level):
    """The least value of the footprint of each texel of ``level``, the footprint of the last texel of an odd parent included.

    Level 0 is the 2 x 2 minimum of the depth, so level n is n + 1 halvings of it.
    """
    image = values
    for _ in range(level + 1):
        height, width = image.shape
        out_h, out_w = max(1, height // 2), max(1, width // 2)
        out = np.empty((out_h, out_w))
        for y in range(out_h):
            for x in range(out_w):
                y1 = y * 2 + 2 + (1 if height % 2 and y == out_h - 1 else 0)
                x1 = x * 2 + 2 + (1 if width % 2 and x == out_w - 1 else 0)
                out[y, x] = image[y * 2:y1, x * 2:x1].min()
        image = out
    return image


def test_the_level_count_runs_from_half_the_depth_down_to_one_texel():
    assert level_count(64, 64) == 6
    assert level_count(96, 54) == 6
    assert level_count(1, 1) == 1


@pytest.mark.parametrize('size', [(64, 64), (96, 54), (37, 21)])
def test_every_level_is_the_least_depth_of_its_footprint(window, size):
    rng = np.random.default_rng(size[0])
    values = rng.uniform(0.1, 0.9, size=(size[1], size[0])).astype('f4')
    pyramid = HiZ()
    texture = depth_texture(values)
    try:
        built = pyramid.build(texture, size)
        assert pyramid.levels == level_count(*size)
        for level in range(pyramid.levels):
            assert level_image(built, level) == pytest.approx(reference(values.astype('d'), level), abs=1e-6)
    finally:
        pyramid.release()
        texture.delete()


def test_the_top_level_is_the_nearest_depth_of_the_whole_image(window):
    values = np.full((48, 48), 0.8, 'f4')
    values[17, 33] = 0.2
    pyramid = HiZ()
    texture = depth_texture(values)
    try:
        built = pyramid.build(texture, (48, 48))
        assert level_image(built, pyramid.levels - 1)[0, 0] == pytest.approx(0.2, abs=1e-6)
    finally:
        pyramid.release()
        texture.delete()


def test_a_second_build_of_the_same_size_reuses_the_texture(window):
    pyramid = HiZ()
    texture = depth_texture(np.full((16, 16), 0.5, 'f4'))
    try:
        first = pyramid.build(texture, (16, 16))
        assert pyramid.build(texture, (16, 16)) is first
    finally:
        pyramid.release()
        texture.delete()
