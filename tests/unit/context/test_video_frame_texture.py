"""The texture a movie's frames are copied into: made through the resource interface, filled from a decoder's texture."""
import numpy as np
import pytest

from OpenGLContext.render import resources
from OpenGLContext.render.device import TextureDescription, TextureFormat, TextureKind, TextureUsage
from OpenGLContext.video.playback import FrameTexture

SAMPLER = {'wrap_s': 'CLAMP_TO_EDGE', 'wrap_t': 'CLAMP_TO_EDGE', 'minification': 'AVG_PIXEL',
           'magnification': 'AVG_PIXEL'}


@pytest.fixture
def decoded(gl_context):
    """A texture standing for the decoder's: 8 by 4 texels of one value."""
    texture = resources.create_texture(TextureDescription(
        8, 4, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED | TextureUsage.RENDER))
    texture.write(np.full((4, 8, 4), 90, dtype=np.uint8))
    yield texture
    texture.delete()


def test_a_frame_is_copied_in_from_the_decoders_texture(decoded):
    target = FrameTexture((8, 4), SAMPLER)
    try:
        target.copy_from(decoded.id)
        assert target.gpu.kind is TextureKind.TEXTURE_2D and target.texture == target.gpu.id
        assert (target.gpu.read(floats=False) == 90).all()
    finally:
        target.close()


def test_a_mipmapped_sampler_has_the_whole_chain_filled(decoded):
    target = FrameTexture((8, 4), dict(SAMPLER, minification='DEFAULT'))
    try:
        target.copy_from(decoded.id)
        assert target.gpu.mip_levels == 4
        assert (target.gpu.read(level=3, floats=False) == 90).all()
    finally:
        target.close()


def test_the_decoders_texture_is_left_alone(decoded):
    target = FrameTexture((8, 4), SAMPLER)
    try:
        target.copy_from(decoded.id)
    finally:
        target.close()
    assert (decoded.read(floats=False) == 90).all()


def test_closing_deletes_the_texture_once(gl_context):
    target = FrameTexture((4, 4), SAMPLER)
    target.close()
    target.close()
    assert target.texture == 0
