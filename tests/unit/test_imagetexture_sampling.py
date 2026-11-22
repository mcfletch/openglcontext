"""An image texture's ``minFilter``, ``magFilter`` and repeat fields reach the texture through the interface.

The filter fields hold the numbers graphics headers give ``GL_NEAREST`` and the other filter constants
(:class:`~OpenGLContext.scenegraph.sampler.LegacyFilter`); the node translates them to a sampler
description, so it names no GL constant.  The fixed-function profile clamps with the legacy clamp, which
a sampler description cannot name.
"""
import pytest

from OpenGLContext.render.device import FilterMode, MipmapMode, WrapMode
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.imagetexture import MMImageTexture, PixelTexture
from OpenGLContext.scenegraph.sampler import LegacyFilter, legacy_description
from OpenGLContext.testing.scenes import drawn_image, scene_context

#: The values OpenGL's headers give the filter constants.
GL_NEAREST, GL_LINEAR = 0x2600, 0x2601
GL_NEAREST_MIPMAP_NEAREST, GL_LINEAR_MIPMAP_NEAREST = 0x2700, 0x2701
GL_NEAREST_MIPMAP_LINEAR, GL_LINEAR_MIPMAP_LINEAR = 0x2702, 0x2703


class TestTheLegacyFilterValues:
    @pytest.mark.parametrize('value, name', [
        (GL_NEAREST, 'NEAREST'), (GL_LINEAR, 'LINEAR'),
        (GL_NEAREST_MIPMAP_NEAREST, 'NEAREST_MIPMAP_NEAREST'), (GL_LINEAR_MIPMAP_NEAREST, 'LINEAR_MIPMAP_NEAREST'),
        (GL_NEAREST_MIPMAP_LINEAR, 'NEAREST_MIPMAP_LINEAR'), (GL_LINEAR_MIPMAP_LINEAR, 'LINEAR_MIPMAP_LINEAR'),
    ])
    def test_each_value_is_the_number_of_its_gl_constant(self, value, name):
        assert LegacyFilter(value).name == name

    @pytest.mark.parametrize('value, pixel, mipmap', [
        (GL_NEAREST, FilterMode.NEAREST, MipmapMode.NONE),
        (GL_LINEAR, FilterMode.LINEAR, MipmapMode.NONE),
        (GL_NEAREST_MIPMAP_LINEAR, FilterMode.NEAREST, MipmapMode.LINEAR),
        (GL_LINEAR_MIPMAP_NEAREST, FilterMode.LINEAR, MipmapMode.NEAREST),
    ])
    def test_a_filter_is_a_texel_filter_and_a_mip_level_mode(self, value, pixel, mipmap):
        assert LegacyFilter(value).sampling() == (pixel, mipmap)

    def test_the_fields_default_to_nearest_and_the_mip_mapped_node_to_linear_over_nearest_levels(self):
        assert PixelTexture().minFilter == GL_NEAREST and PixelTexture().magFilter == GL_NEAREST
        assert MMImageTexture().minFilter == GL_LINEAR_MIPMAP_NEAREST


class TestTheDescription:
    def test_the_filters_and_wraps_are_the_fields(self):
        description = legacy_description(GL_LINEAR_MIPMAP_LINEAR, GL_NEAREST, True, False)
        assert (description.min_filter, description.mipmap) == (FilterMode.LINEAR, MipmapMode.LINEAR)
        assert description.mag_filter is FilterMode.NEAREST
        assert (description.wrap_s, description.wrap_t) == (WrapMode.REPEAT, WrapMode.CLAMP_TO_EDGE)

    def test_a_magnification_filter_with_levels_reads_as_its_texel_filter(self):
        assert legacy_description(GL_LINEAR, GL_LINEAR_MIPMAP_LINEAR, True, True).mag_filter is FilterMode.LINEAR

    def test_a_value_that_is_no_filter_is_refused_by_number(self):
        with pytest.raises(ValueError, match='9999'):
            legacy_description(9999, GL_LINEAR, True, True)


def textured(**fields):
    texture = PixelTexture(image=[2, 2, 3, 0xFF0000, 0x00FF00, 0x0000FF, 0xFFFF00], **fields)
    return [basenodes.Shape(
        appearance=basenodes.Appearance(material=basenodes.Material(), texture=texture),
        geometry=basenodes.Box())]


COMPATIBILITY = {'OPENGLCONTEXT_PROFILE': 'compatibility', 'OPENGLCONTEXT_IBL': 'off'}


@pytest.fixture
def drawn(monkeypatch):
    """Draw a frame of a scene and answer the texture its image texture drew with.

    Only the fixed-function profile draws a node through its ``render``; a shader pass
    binds the texture its ``compile`` made.
    """
    from OpenGLContext.scenegraph import imagetexture
    found = []
    original = imagetexture._Texture.render

    def render(self, *arguments, **named):
        result = original(self, *arguments, **named)
        found.append(self.cached(named['mode']))
        return result

    monkeypatch.setattr(imagetexture._Texture, 'render', render)

    def draw(context):
        del found[:]
        drawn_image(context)
        assert found, 'the node was not drawn through its render'
        return found[-1]
    return draw


def parameters(GL, texture):
    """The sampling state of ``texture``: min and mag filter, wrap s and t."""
    GL.glBindTexture(GL.GL_TEXTURE_2D, texture.gpu.id)
    return tuple(int(GL.glGetTexParameteriv(GL.GL_TEXTURE_2D, name)) for name in (
        GL.GL_TEXTURE_MIN_FILTER, GL.GL_TEXTURE_MAG_FILTER, GL.GL_TEXTURE_WRAP_S, GL.GL_TEXTURE_WRAP_T))


@pytest.mark.usefixtures('desktop_gl')
class TestInTheFixedFunctionProfile:
    def test_a_frame_leaves_the_texture_with_the_fields_filters_and_the_legacy_clamp(self, drawn):
        from OpenGL import GL
        scene = textured(minFilter=GL_LINEAR, magFilter=GL_NEAREST, repeatS=False, repeatT=True)
        with scene_context(scene, environment=COMPATIBILITY) as context:
            texture = drawn(context)
            assert parameters(GL, texture) == (GL_LINEAR, GL_NEAREST, GL.GL_CLAMP, GL.GL_REPEAT)

    def test_a_field_changed_between_frames_reaches_the_texture(self, drawn):
        from OpenGL import GL
        scene = textured(minFilter=GL_NEAREST)
        with scene_context(scene, environment=COMPATIBILITY) as context:
            assert parameters(GL, drawn(context))[0] == GL_NEAREST
            scene[0].appearance.texture.minFilter = GL_LINEAR
            assert parameters(GL, drawn(context))[0] == GL_LINEAR

    def test_a_wrap_changed_between_frames_reaches_the_texture(self, drawn):
        from OpenGL import GL
        scene = textured(repeatS=True)
        with scene_context(scene, environment=COMPATIBILITY) as context:
            assert parameters(GL, drawn(context))[2] == GL.GL_REPEAT
            scene[0].appearance.texture.repeatS = False
            assert parameters(GL, drawn(context))[2] == GL.GL_CLAMP

    def test_a_still_frame_sets_the_sampling_once(self, drawn, monkeypatch):
        from OpenGLContext.backends.common.resources import Texture
        made = []
        original = Texture.set_sampling
        monkeypatch.setattr(Texture, 'set_sampling', lambda self, description: (made.append(1), original(self, description)))
        with scene_context(textured(), environment=COMPATIBILITY) as context:
            for _ in range(2):
                drawn(context)
            before = len(made)
            assert before >= 1
            for _ in range(3):
                drawn(context)
        assert len(made) == before
