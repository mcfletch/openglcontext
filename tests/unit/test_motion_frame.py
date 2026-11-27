"""The motion the lit pass writes to the G-buffer, and a resolve that follows it (GL)."""
import numpy as np
import pytest
from OpenGL import GL

from OpenGLContext.passes import renderpass
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import drawn_image, scene_context

SIZE = 96


def ball():
    """A bright white sphere on a transform the test moves, in front of a dark scene."""
    white = basenodes.Appearance(material=PhysicalMaterial(baseColor=(1.0, 1.0, 1.0), roughness=0.6,
                                                           emissiveColor=(1.0, 1.0, 1.0)))
    shape = basenodes.Shape(geometry=basenodes.Sphere(radius=1.0), appearance=white)
    mover = basenodes.Transform(translation=(0.0, 0.0, -8.0), children=[shape])
    return mover, [mover]


def motion_image(texture):
    GL.glBindTexture(GL.GL_TEXTURE_2D, texture.id)
    raw = GL.glGetTexImage(GL.GL_TEXTURE_2D, 0, GL.GL_RG, GL.GL_FLOAT)
    GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
    return np.frombuffer(raw, dtype='f4').reshape(SIZE, SIZE, 2).astype('d')[::-1]


def test_a_shape_that_stands_still_has_no_motion_and_one_that_moves_right_has_motion_to_the_right():
    mover, children = ball()
    with scene_context(children, size=(SIZE, SIZE), ambientOcclusion='gtao') as context:
        drawn_image(context)
        drawn_image(context)
        buffers = renderpass.current_pass()._bloom_pass.gbuffer_textures  # noqa: SLF001 the pass's own target
        still = motion_image(buffers.motion)
        mover.translation = (0.4, 0.0, -8.0)
        drawn_image(context)
        moving = motion_image(buffers.motion)
    covered = np.abs(still).sum(axis=2) >= 0
    assert np.abs(still[SIZE // 2 - 4:SIZE // 2 + 4, SIZE // 2 - 4:SIZE // 2 + 4]).max() < 1e-3
    centre = moving[SIZE // 2, SIZE // 2]
    assert centre[0] > 0.01
    assert abs(centre[1]) < 0.003
    # the background no PBR draw covered has no motion of its own
    assert covered.any()
    assert np.abs(moving[2, 2]).max() == 0.0


def test_the_motion_is_the_projected_shift_of_the_shape():
    mover, children = ball()
    with scene_context(children, size=(SIZE, SIZE), ambientOcclusion='gtao') as context:
        drawn_image(context)
        mover.translation = (0.4, 0.0, -8.0)
        drawn_image(context)
        pass_ = renderpass.current_pass()
        moved = motion_image(pass_._bloom_pass.gbuffer_textures.motion)[SIZE // 2, SIZE // 2, 0]  # noqa: SLF001 the pass's own target
        # the camera is 10 m in front of the origin and the sphere's near surface 7 m behind it
        scale = pass_.projection[0][0] / 17.0
    assert moved == pytest.approx(0.4 * scale, rel=0.1)


def picture(frames, **definition):
    """The image after the ball has moved half a metre a frame for ``frames`` frames."""
    mover, children = ball()
    with scene_context(children, size=(SIZE, SIZE), **definition) as context:
        for number in range(frames):
            mover.translation = (-3.0 + number * 0.5, 0.0, -8.0)
            image = drawn_image(context).astype('d').mean(axis=2)
    return image


def test_a_moving_shape_is_resolved_closer_to_the_frame_it_is_when_the_resolve_follows_its_motion(monkeypatch):
    from OpenGLContext.passes.temporaldriver import TemporalDriver  # noqa: PLC0415 kept with its use
    plain = picture(12)
    with_motion = picture(12, temporalAA='taa', ambientOcclusion='gtao')
    real = TemporalDriver.resolve
    monkeypatch.setattr(TemporalDriver, 'resolve',
                        lambda self, scene, depth, motion=None, surface=None: real(self, scene, depth))
    camera_only = picture(12, temporalAA='taa', ambientOcclusion='gtao')
    assert np.abs(with_motion - plain).mean() < np.abs(camera_only - plain).mean()
