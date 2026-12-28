"""One mapping from X3D's boundary modes and filters to a sampler, read by the GL textures and by the WebGPU pass."""
import pytest

from OpenGLContext.passes.device.framescene import SamplerState, sampler_state
from OpenGLContext.render.device import FilterMode, MipmapMode, WrapMode
from OpenGLContext.scenegraph import sampler
from vrml.x3d import nodes as x3d

NEAREST, LINEAR = FilterMode.NEAREST, FilterMode.LINEAR
NONE, NEAR, LIN = MipmapMode.NONE, MipmapMode.NEAREST, MipmapMode.LINEAR

MINIFICATIONS = [
    ('AVG_PIXEL', LINEAR, NONE), ('NEAREST_PIXEL', NEAREST, NONE),
    ('AVG_PIXEL_AVG_MIPMAP', LINEAR, LIN), ('AVG_PIXEL_NEAREST_MIPMAP', LINEAR, NEAR),
    ('NEAREST_PIXEL_AVG_MIPMAP', NEAREST, LIN), ('NEAREST_PIXEL_NEAREST_MIPMAP', NEAREST, NEAR),
    ('DEFAULT', LINEAR, LIN),
]

WRAPS = [
    ('REPEAT', WrapMode.REPEAT, 'repeat'), ('MIRRORED_REPEAT', WrapMode.MIRROR_REPEAT, 'mirror'),
    ('CLAMP', WrapMode.CLAMP_TO_EDGE, 'clamp'), ('CLAMP_TO_EDGE', WrapMode.CLAMP_TO_EDGE, 'clamp'),
]


def _found(wrap='REPEAT', minification='DEFAULT', magnification='DEFAULT', **more):
    return {'wrap_s': wrap, 'wrap_t': wrap, 'minification': minification, 'magnification': magnification, **more}


@pytest.mark.parametrize(('name', 'pixel', 'mipmap'), MINIFICATIONS)
def test_a_minification_filter_is_a_level_filter_and_a_mip_mode(name, pixel, mipmap):
    description = sampler.description_of(_found(minification=name))
    assert (description.min_filter, description.mipmap) == (pixel, mipmap)


@pytest.mark.parametrize(('name', 'expected'), [('AVG_PIXEL', LINEAR), ('NEAREST_PIXEL', NEAREST), ('DEFAULT', LINEAR)])
def test_a_magnification_filter_is_linear_unless_nearest_is_named(name, expected):
    assert sampler.description_of(_found(magnification=name)).mag_filter is expected


@pytest.mark.parametrize(('name', 'mode', 'webgpu'), WRAPS)
def test_a_boundary_mode_is_a_wrap_mode(name, mode, webgpu):
    description = sampler.description_of(_found(wrap=name, wrap_r=name))
    assert (description.wrap_s, description.wrap_t, description.wrap_r) == (mode,) * 3


@pytest.mark.parametrize(('border', 'expected'), [(True, WrapMode.CLAMP_TO_BORDER), (False, WrapMode.CLAMP_TO_EDGE)])
def test_clamping_to_the_boundary_needs_a_device_with_a_border_colour(border, expected):
    assert sampler.description_of(_found(wrap='CLAMP_TO_BOUNDARY'), border).wrap_s is expected


def test_a_sampler_with_no_depth_axis_repeats_along_it():
    assert sampler.description_of(_found()).wrap_r is WrapMode.REPEAT


@pytest.mark.parametrize('legacy', list(sampler.LegacyFilter))
def test_a_legacy_filter_is_the_filter_its_name_gives(legacy):
    level, _, mips = legacy.name.partition('_MIPMAP_')
    assert legacy.sampling() == (FilterMode[level.split('_')[0]], MipmapMode[mips] if mips else MipmapMode.NONE)


def _texture(**fields):
    return x3d.ImageTexture(textureProperties=x3d.TextureProperties(**fields))


@pytest.mark.parametrize(('name', 'pixel', 'mipmap'), MINIFICATIONS[:-1])
def test_the_webgpu_pass_reads_the_filters_the_gl_textures_do(name, pixel, mipmap):
    state = sampler_state(_texture(minificationFilter=name, magnificationFilter='NEAREST_PIXEL'))
    assert state.min_filter == pixel.value
    assert state.filter == 'nearest'
    assert state.mips is (mipmap is not NONE)
    assert state.mipmap == (mipmap.value if mipmap is not NONE else 'linear')


@pytest.mark.parametrize(('name', 'mode', 'webgpu'), WRAPS + [('CLAMP_TO_BOUNDARY', None, 'clamp')])
def test_the_webgpu_pass_reads_the_boundary_modes_the_gl_textures_do(name, mode, webgpu):
    state = sampler_state(_texture(boundaryModeS=name, boundaryModeT=name))
    assert (state.wrap_s, state.wrap_t, state.wrap_r) == (webgpu, webgpu, '')


def test_no_texture_repeats_and_filters_linearly_with_mips():
    assert sampler_state(None) == SamplerState('linear', 'linear', 'linear', 'repeat', 'repeat', True)
