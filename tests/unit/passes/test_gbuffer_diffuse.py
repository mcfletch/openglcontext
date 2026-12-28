"""What the G-buffer holds of a surface's diffuse light, for bounce light and occlusion (GL).

The values are those ``shaders/slang/_lit_shade.slang`` writes: the diffuse colour less the metal share, the occlusion
map's share and what a clear coat and translucency take; and in the ambient light's alpha, that light over the part of it
that arrives in front.
"""
import numpy as np
import pytest
from OpenGL import GL
from PIL import Image

from OpenGLContext.passes import renderpass
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.imagedata import ImageDataTexture
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import drawn_image, scene_context

SIZE = 64


def _centre(texture, channels=4):
    GL.glBindTexture(GL.GL_TEXTURE_2D, texture.id)
    raw = GL.glGetTexImage(GL.GL_TEXTURE_2D, 0, GL.GL_RGBA, GL.GL_FLOAT)
    GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
    return np.frombuffer(raw, dtype='f4').reshape(SIZE, SIZE, 4)[SIZE // 2, SIZE // 2, :channels].astype('d')


LIT = pytest.mark.parametrize('lighting', ['pixel', 'vertex'])


def _written(**material):
    """The diffuse colour and the ambient diffuse light at the centre of a ball of ``material``."""
    ball = basenodes.Shape(geometry=basenodes.Sphere(radius=1.5), appearance=basenodes.Appearance(
        material=PhysicalMaterial(baseColor=(0.8, 0.6, 0.4), metallic=0.0, roughness=0.9, **material)))
    with scene_context([basenodes.Transform(translation=(0, 0, -6), children=[ball])],
                       size=(SIZE, SIZE), occlusion={'method': 'screen'}) as context:
        drawn_image(context)
        textures = renderpass.current_pass()._bloom_pass.gbuffer_textures  # noqa: SLF001 the pass's own target
        return _centre(textures.diffuse_colour, 3), _centre(textures.ambient_diffuse)


def _half_occluded():
    return ImageDataTexture(image=Image.new('RGB', (4, 4), (128, 128, 128)))


@LIT
def test_a_plain_surface_writes_its_base_colour_and_a_share_of_one(lighting):
    colour, ambient = _written(lighting=lighting)
    assert colour == pytest.approx((0.8, 0.6, 0.4), abs=3 / 255)
    assert ambient[3] == pytest.approx(1.0, abs=1e-3)


@LIT
def test_the_occlusion_map_scales_the_diffuse_colour(lighting):
    colour, _ambient = _written(occlusionTexture=_half_occluded(), lighting=lighting)
    assert colour == pytest.approx(np.array((0.8, 0.6, 0.4)) * 128 / 255, abs=3 / 255)


def test_a_clear_coat_scales_the_diffuse_colour_by_what_it_passes():
    """Seen head on the coat reflects 0.04 of the light."""
    colour, _ambient = _written(clearcoat=1.0)
    assert colour == pytest.approx(np.array((0.8, 0.6, 0.4)) * 0.96, abs=3 / 255)


@LIT
def test_a_translucent_surface_keeps_the_share_it_reflects_and_says_what_comes_from_behind(lighting):
    colour, ambient = _written(diffuseTransmission=0.5, diffuseTransmissionColor=(1.0, 1.0, 1.0), lighting=lighting)
    assert colour == pytest.approx(np.array((0.8, 0.6, 0.4)) * 0.5, abs=3 / 255)
    assert 1.2 < ambient[3] <= 3.0
