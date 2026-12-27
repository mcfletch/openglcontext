"""The G-buffer the lit pass writes for the screen-space passes (GL).

A metallic sphere is drawn with ambient occlusion on, which turns the PBR program's G-buffer outputs on, and
the attachments are read back from the scene target.
"""
import numpy as np
import pytest
from OpenGL import GL

from OpenGLContext.passes import gbuffer, normalcoding, renderpass
from OpenGLContext.testing.scenes import drawn_image, scene_context


def sphere():
    """A copper-coloured metal sphere 6 m in front of the camera, lit by the environment."""
    from OpenGLContext.scenegraph import basenodes  # noqa: PLC0415 kept with its use
    from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: PLC0415 kept with its use
    ball = basenodes.Shape(geometry=basenodes.Sphere(radius=1.5), appearance=basenodes.Appearance(
        material=PhysicalMaterial(baseColor=(0.8, 0.5, 0.3), metallic=0.8, roughness=0.3)))
    return [basenodes.Transform(translation=(0, 0, -6), children=[ball])]


SIZE = 96


def _read(texture, channels, width=SIZE, height=SIZE):
    GL.glBindTexture(GL.GL_TEXTURE_2D, texture.id)
    form = {2: GL.GL_RG, 4: GL.GL_RGBA}[channels]
    raw = GL.glGetTexImage(GL.GL_TEXTURE_2D, 0, form, GL.GL_FLOAT)
    GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
    return np.frombuffer(raw, dtype='f4').reshape(height, width, channels).astype('d')[::-1]


@pytest.fixture
def frame():
    with scene_context(sphere(), size=(SIZE, SIZE), occlusion={'method': 'screen'}) as context:
        image = drawn_image(context)
        textures = renderpass.current_pass()._bloom_pass.gbuffer_textures  # noqa: SLF001 the pass's own target
        assert textures is not None
        yield context, image, textures


def test_the_normal_attachment_holds_the_view_space_normal_of_the_visible_surface(frame):
    _context, _image, textures = frame
    normals = normalcoding.decode(_read(textures.normal, 2))
    centre = normals[SIZE // 2, SIZE // 2]
    assert centre[2] > 0.99
    right = normals[SIZE // 2, SIZE // 2 + 5]
    left = normals[SIZE // 2, SIZE // 2 - 5]
    assert right[0] > 0.1 > -0.1 > left[0]
    assert np.linalg.norm(right) == pytest.approx(1.0, abs=1e-3)


def test_the_surface_attachment_holds_roughness_metallic_and_class(frame):
    _context, _image, textures = frame
    surface = _read(textures.surface, 4)
    roughness, metallic, kind = gbuffer.decode_surface(surface)
    assert roughness[SIZE // 2, SIZE // 2] == pytest.approx(0.3, abs=0.01)
    assert metallic[SIZE // 2, SIZE // 2] == pytest.approx(0.8, abs=0.01)
    assert kind[SIZE // 2, SIZE // 2] == gbuffer.SURFACE_OPAQUE


def test_a_pixel_no_surface_covers_is_class_zero_with_no_light(frame):
    _context, _image, textures = frame
    _roughness, _metallic, kind = gbuffer.decode_surface(_read(textures.surface, 4))
    assert kind[2, 2] == gbuffer.SURFACE_NONE
    assert _read(textures.ambient_diffuse, 4)[2, 2, :3].max() == 0.0
    assert np.abs(_read(textures.normal, 2)[2, 2]).max() == 0.0


def test_the_ambient_attachments_hold_the_image_based_light_the_surface_reflects(frame):
    _context, _image, textures = frame
    diffuse = _read(textures.ambient_diffuse, 4)[SIZE // 2, SIZE // 2, :3]
    specular = _read(textures.ambient_specular, 4)[SIZE // 2, SIZE // 2, :3]
    assert diffuse.min() > 0.0
    assert specular.min() > 0.0


def test_the_lit_colour_is_the_same_with_the_attachments_as_without(monkeypatch):
    from OpenGLContext.passes.ambientocclusion import AmbientOcclusion  # noqa: PLC0415 kept with its use
    monkeypatch.setattr(AmbientOcclusion, 'apply', lambda self, scene, *args, **named: scene)
    with scene_context(sphere(), size=(SIZE, SIZE)) as context:
        plain = drawn_image(context).astype(int)
    with scene_context(sphere(), size=(SIZE, SIZE), occlusion={'method': 'screen'}) as context:
        written = drawn_image(context).astype(int)
    assert np.abs(plain - written).max() <= 2


def test_switching_the_option_off_and_on_again_keeps_drawing():
    with scene_context(sphere(), size=(SIZE, SIZE), occlusion={'method': 'screen'}) as context:
        first = drawn_image(context).astype(int)
        context.contextDefinition.occlusion.method = 'off'
        off = drawn_image(context).astype(int)
        assert renderpass.current_pass().framePlan.gbuffer is False  # noqa: SLF001 whether the frame wrote the G-buffer
        context.contextDefinition.occlusion.method = 'screen'
        again = drawn_image(context).astype(int)
    # the search turns from frame to frame, which moves the few pixels at the silhouette
    assert np.abs(first - again).mean() < 1.5
    assert np.abs(first - again)[SIZE // 2 - 3:SIZE // 2 + 3, SIZE // 2 - 3:SIZE // 2 + 3].max() <= 4
    assert off[SIZE // 2, SIZE // 2].min() > 150


def test_a_context_with_too_few_draw_buffers_draws_without_the_option(monkeypatch, caplog):
    from OpenGLContext.render.capabilities import RenderCapabilities  # noqa: PLC0415 kept with its use
    real = RenderCapabilities.limit
    monkeypatch.setattr(RenderCapabilities, 'limit',
                        lambda self, name, default=0: 4 if name == 'max_draw_buffers' else real(self, name, default))
    with caplog.at_level('INFO'):
        with scene_context(sphere(), size=(SIZE, SIZE), occlusion={'method': 'screen'}) as context:
            image = drawn_image(context)
            assert renderpass.current_pass().framePlan.gbuffer is False  # noqa: SLF001 whether the frame wrote the G-buffer
    assert image[SIZE // 2, SIZE // 2].min() > 150
    assert 'draw buffers' in caplog.text
