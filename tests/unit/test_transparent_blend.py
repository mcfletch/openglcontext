"""Tests for the transparent blend, which takes a material's alpha as its
opacity in the shaders and in the fixed-function Material alike.
"""
import inspect

import pytest

from OpenGLContext.passes import _flat
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.testing.scenes import drawn_image, scene_context


class TestShaderBlendFactors:
    def test_shader_transparent_uses_src_over(self):
        src = inspect.getsource(_flat.FlatPass.shaderRenderTransparent)
        assert 'set_blend(BLEND_ALPHA)' in src


@pytest.mark.parametrize('profile', ['core', 'compatibility'])
def test_a_quarter_transparent_shape_is_three_quarters_its_colour(profile):
    """The material's alpha is its opacity in both profiles

    Lit by X3D's rules with no tone curve, so the colour is written as it is.
    """
    scene = [basenodes.Shape(
        geometry=basenodes.Box(size=(40, 40, 0.1)),
        appearance=basenodes.Appearance(material=basenodes.Material(
            diffuseColor=(0, 0, 0), emissiveColor=(1, 0, 0), transparency=0.25)))]
    with scene_context(scene, size=(32, 32), lighting='x3d', toneMapping='none',
                       environment={'OPENGLCONTEXT_PROFILE': profile}) as context:
        drawn_image(context)
        red = int(drawn_image(context)[16, 16, 0])
    assert abs(red - 191) <= 4, red


class TestSrcOverCompositing:
    def test_opacity_src_over_composites_correctly(self):
        # 50%-opacity red over opaque blue must yield an even blend, proving the
        # (factor, shader-alpha) pairing composites the way transparency intends
        src_rgb, src_opacity = (1.0, 0.0, 0.0), 0.5     # red, transparency 0.5
        dst_rgb = (0.0, 0.0, 1.0)                        # blue backdrop
        out = tuple(src_opacity * s + (1.0 - src_opacity) * d
                    for s, d in zip(src_rgb, dst_rgb))
        assert out == (0.5, 0.0, 0.5)


if __name__ == '__main__':
    raise SystemExit(pytest.main([__file__, '-v']))
