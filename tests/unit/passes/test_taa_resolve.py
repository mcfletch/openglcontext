"""The temporal resolve: converging on the anti-aliased image, and carrying history through a moving camera (GL).

A slanted edge is drawn with each frame's jittered projection, resolved, and compared with the same edge
drawn at eight times the size and averaged down, which is the coverage each pixel should converge to.
"""
import numpy as np
import pytest
from OpenGL import GL

from OpenGLContext.passes import shadowmath, temporalaa
from OpenGLContext.passes.taapass import TemporalResolve, camera_motion_pixels, colour_box_sigmas
from OpenGLContext.render import programs, resources, targets
from OpenGLContext.render.device import (
    ColorOps, DepthOps, FilterMode, MipmapMode, SamplerDescription, TextureDescription, TextureFormat,
    TextureTarget, TextureUsage, WrapMode,
)
from OpenGLContext.testing.glcontext import gl_available, hidden_window

SIZE = 64

_VERTEX = '''#version 330 core
uniform mat4 viewProjection;
uniform vec3 corners[6];
void main() {
    gl_Position = viewProjection * vec4(corners[gl_VertexID], 1.0);
}
'''

_FRAGMENT = '''#version 330 core
out vec4 colour;
void main() { colour = vec4(1.0, 1.0, 1.0, 1.0); }
'''

#: The half plane to the right of the line from (-2, -3) to (2, 3), at depth 5, as two triangles.
_CORNERS = np.array([
    [-2, -3, -5], [2, 3, -5], [22, 3, -5],
    [-2, -3, -5], [22, 3, -5], [18, -3, -5],
], dtype='f')


class TestWhatTheMatricesSay:
    def test_a_still_camera_moves_nothing(self):
        assert camera_motion_pixels(np.identity(4), (1920, 1080)) == 0.0

    def test_a_shift_of_one_texel_is_one_pixel(self):
        reproject = np.identity(4)
        reproject[3, 0] = 2.0 / 640
        assert camera_motion_pixels(reproject, (640, 360)) == pytest.approx(1.0)

    def test_the_colour_box_narrows_from_two_sigmas_at_rest_to_under_one_in_motion(self):
        assert colour_box_sigmas(0.0) == 2.0
        assert colour_box_sigmas(100.0) == pytest.approx(0.75)
        assert colour_box_sigmas(2.0) == pytest.approx(1.375)


@pytest.fixture(scope='module')
def scene():
    if not gl_available():
        pytest.skip('no GL context can be made here')
    with hidden_window('temporal resolve', size=(SIZE, SIZE)):
        linked = programs.build_program(vertex=_VERTEX, fragment=_FRAGMENT, label='edge').id
        vao = resources.create_vertex_array()
        yield linked, vao
        GL.glDeleteProgram(linked)
        vao.delete()


def _depth_texture(size):
    texture = resources.create_texture(TextureDescription(
        size, size, TextureFormat.DEPTH32_FLOAT, TextureUsage.SAMPLED | TextureUsage.RENDER))
    texture.set_sampling(SamplerDescription(
        FilterMode.NEAREST, FilterMode.NEAREST, MipmapMode.NONE, WrapMode.CLAMP_TO_EDGE, WrapMode.CLAMP_TO_EDGE))
    texture.unbind()
    return texture


def _colour_texture(size):
    texture = resources.create_texture(TextureDescription(
        size, size, TextureFormat.RGBA16_FLOAT, TextureUsage.SAMPLED | TextureUsage.RENDER))
    texture.set_sampling(SamplerDescription(
        FilterMode.NEAREST, FilterMode.NEAREST, MipmapMode.NONE, WrapMode.CLAMP_TO_EDGE, WrapMode.CLAMP_TO_EDGE))
    texture.unbind()
    return texture


class Frame:
    """A colour and depth pair an edge is drawn into."""

    def __init__(self, size):
        self.size = size
        self.colour = _colour_texture(size)
        self.depth = _depth_texture(size)
        self.target = targets.create_target([TextureTarget(self.colour)], TextureTarget(self.depth), 'edge')

    def draw(self, program_and_vao, view_projection):
        program, vao = program_and_vao
        with self.target.begin([ColorOps(clear=(0.0, 0.0, 0.0, 1.0))], DepthOps(), viewport=(0, 0, self.size, self.size)):
            GL.glEnable(GL.GL_DEPTH_TEST)
            GL.glUseProgram(program)
            GL.glUniformMatrix4fv(GL.glGetUniformLocation(program, 'viewProjection'), 1, GL.GL_FALSE,
                                  np.ascontiguousarray(view_projection, 'f'))
            GL.glUniform3fv(GL.glGetUniformLocation(program, 'corners'), 6, _CORNERS)
            vao.bind()
            GL.glDrawArrays(GL.GL_TRIANGLES, 0, 6)
            resources.unbind_vertex_array()
            GL.glUseProgram(0)

    def delete(self):
        for each in (self.target, self.colour, self.depth):
            each.delete()


def _read(texture, size):
    GL.glBindTexture(GL.GL_TEXTURE_2D, texture.id)
    raw = GL.glGetTexImage(GL.GL_TEXTURE_2D, 0, GL.GL_RGBA, GL.GL_FLOAT)
    GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
    return np.frombuffer(raw, dtype='f4').reshape(size, size, 4)[..., 0].astype('d')


def _view_projection(shift=0.0):
    projection = shadowmath.perspective_matrix(1.0, 1.0, 0.1, 50.0).astype('d')
    view = np.identity(4)
    view[3, 0] = -shift
    return view @ projection


def _reference(program_and_vao, view_projection):
    """The coverage of each pixel, from the same edge drawn eight times the size and averaged."""
    big = Frame(SIZE * 8)
    try:
        big.draw(program_and_vao, view_projection)
        return _read(big.colour, SIZE * 8).reshape(SIZE, 8, SIZE, 8).mean(axis=(1, 3))
    finally:
        big.delete()


def _resolved_after(program_and_vao, plan, shifts, believed=None):
    """Each of ``shifts`` drawn as one frame of ``plan`` and resolved; the last result, as an image.

    ``believed`` gives the shift the resolve is told each frame's camera had, where it is not the
    shift the frame was drawn with. The frame is drawn at the plan's internal size, and the image
    answered is SIZE pixels across.
    """
    resolve = TemporalResolve()
    frame = Frame(round(SIZE * plan.effective_scale))
    try:
        image = None
        for number, shift in enumerate(shifts):
            view_projection = _view_projection(shift)
            planned = plan.begin_frame(size=(SIZE, SIZE), fov=1.0, layout='one', scene=1)
            jittered = plan.jitter.jittered(view_projection, planned.index, planned.internal_size)
            frame.draw(program_and_vao, jittered)
            told = view_projection if believed is None else _view_projection(believed[number])
            resolved = resolve.resolve(frame.colour, frame.depth, planned, told, plan.accumulation)
            image = _read(resolved, SIZE)
        return image
    finally:
        frame.delete()
        resolve.release()


def _aliased_at(program_and_vao, view_projection, size):
    frame = Frame(size)
    try:
        frame.draw(program_and_vao, view_projection)
        return _read(frame.colour, size)
    finally:
        frame.delete()


def _aliased(program_and_vao, view_projection):
    return _aliased_at(program_and_vao, view_projection, SIZE)


def test_a_still_edge_converges_on_the_coverage_each_pixel_has(scene):
    reference = _reference(scene, _view_projection())
    plain = _aliased(scene, _view_projection())
    resolved = _resolved_after(scene, temporalaa.TemporalPlan(mode='taa'), [0.0] * 16)
    plain_error = np.abs(plain - reference).mean()
    resolved_error = np.abs(resolved - reference).mean()
    assert plain_error > 0.003
    assert resolved_error < plain_error / 2


def test_a_flat_image_stays_flat_through_every_frame(scene):
    resolve = TemporalResolve()
    colour = _colour_texture(SIZE)
    depth = _depth_texture(SIZE)
    target = targets.create_target([TextureTarget(colour)], TextureTarget(depth), 'flat')
    plan = temporalaa.TemporalPlan(mode='taa')
    try:
        for _ in range(5):
            with target.begin([ColorOps(clear=(0.25, 0.5, 2.0, 1.0))], DepthOps(), viewport=(0, 0, SIZE, SIZE)):
                pass
            planned = plan.begin_frame(size=(SIZE, SIZE), fov=1.0, layout='one', scene=1)
            image = _read(resolve.resolve(colour, depth, planned, _view_projection()), SIZE)
            assert image == pytest.approx(0.25, abs=2e-3)
    finally:
        resolve.release()
        for each in (target, colour, depth):
            each.delete()


def test_history_follows_a_camera_that_moves(scene):
    """The edge is where the camera's matrices put it; told the camera stood still, the resolve smears it."""
    pixel = 2 * 5 * np.tan(0.5) / SIZE
    shifts = [i * 3 * pixel for i in range(8)]
    reference = _reference(scene, _view_projection(shifts[-1]))
    followed = _resolved_after(scene, temporalaa.TemporalPlan(mode='taa'), shifts)
    stood_still = _resolved_after(scene, temporalaa.TemporalPlan(mode='taa'), shifts, believed=[0.0] * len(shifts))
    aliased = _aliased(scene, _view_projection(shifts[-1]))
    followed_error = np.abs(followed - reference).mean()
    assert followed_error < np.abs(aliased - reference).mean()
    assert followed_error * 2 < np.abs(stood_still - reference).mean()


def test_a_reset_gives_the_frame_as_it_was_drawn(scene):
    plan = temporalaa.TemporalPlan(mode='taa')
    resolved = _resolved_after(scene, plan, [0.0])
    assert np.isin(np.round(resolved, 3), [0.0, 1.0]).mean() > 0.9


def _bilinear_up(image, size):
    """``image`` brought to ``size`` pixels across by bilinear filtering, as a plain upscale does."""
    inside = image.shape[0]
    positions = (np.arange(size) + 0.5) * inside / size - 0.5
    low = np.clip(np.floor(positions).astype(int), 0, inside - 1)
    high = np.clip(low + 1, 0, inside - 1)
    t = np.clip(positions - low, 0.0, 1.0)
    rows = image[low] * (1 - t)[:, None] + image[high] * t[:, None]
    return rows[:, low] * (1 - t)[None, :] + rows[:, high] * t[None, :]


class TestUpscaling:
    """A frame drawn at half the size resolves to the full size from the samples of many frames."""

    def test_the_answer_is_the_output_size_while_the_scene_is_half_of_it(self, scene):
        plan = temporalaa.TemporalPlan(mode='taau', scale=0.5)
        resolved = _resolved_after(scene, plan, [0.0] * 2)
        assert resolved.shape == (SIZE, SIZE)

    def test_a_still_edge_converges_closer_to_the_coverage_than_a_bilinear_upscale_of_one_frame(self, scene):
        reference = _reference(scene, _view_projection())
        small = _aliased_at(scene, _view_projection(), SIZE // 2)
        plain_error = np.abs(_bilinear_up(small, SIZE) - reference).mean()
        plan = temporalaa.TemporalPlan(mode='taau', scale=0.5)
        resolved = _resolved_after(scene, plan, [0.0] * 32)
        assert np.abs(resolved - reference).mean() < plain_error / 2

    def test_a_flat_image_stays_flat_through_every_frame(self, scene):
        resolve = TemporalResolve()
        inside = SIZE // 2
        colour, depth = _colour_texture(inside), _depth_texture(inside)
        target = targets.create_target([TextureTarget(colour)], TextureTarget(depth), 'flat')
        plan = temporalaa.TemporalPlan(mode='taau', scale=0.5)
        try:
            for _ in range(5):
                with target.begin([ColorOps(clear=(0.25, 0.5, 2.0, 1.0))], DepthOps(), viewport=(0, 0, inside, inside)):
                    pass
                planned = plan.begin_frame(size=(SIZE, SIZE), fov=1.0, layout='one', scene=1)
                image = _read(resolve.resolve(colour, depth, planned, _view_projection()), SIZE)
                assert image == pytest.approx(0.25, abs=2e-3)
        finally:
            resolve.release()
            for each in (target, colour, depth):
                each.delete()


def _poke(texture, x, y, value):
    """Set the texel at (``x``, ``y``) of ``texture`` to ``value`` in every channel."""
    GL.glBindTexture(GL.GL_TEXTURE_2D, texture.id)
    GL.glTexSubImage2D(GL.GL_TEXTURE_2D, 0, x, y, 1, 1, GL.GL_RGBA, GL.GL_FLOAT, np.full(4, value, 'f4'))
    GL.glBindTexture(GL.GL_TEXTURE_2D, 0)


def _read_all(texture, size):
    GL.glBindTexture(GL.GL_TEXTURE_2D, texture.id)
    raw = GL.glGetTexImage(GL.GL_TEXTURE_2D, 0, GL.GL_RGBA, GL.GL_FLOAT)
    GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
    return np.frombuffer(raw, dtype='f4').reshape(size, size, 4)


@pytest.mark.parametrize('value', [np.nan, np.inf], ids=['nan', 'infinity'])
@pytest.mark.parametrize('mode, scale', [('taa', 1.0), ('taau', 0.5)])
@pytest.mark.parametrize('where', ['scene', 'history'])
def test_a_texel_that_is_not_finite_stays_out_of_the_resolve(scene, value, mode, scale, where):
    """The texel is black where it is in the scene, and nothing of it is left once the scene is finite again."""
    resolve = TemporalResolve()
    inside = round(SIZE * scale)
    colour, depth = _colour_texture(inside), _depth_texture(inside)
    target = targets.create_target([TextureTarget(colour)], TextureTarget(depth), 'flat')
    plan = temporalaa.TemporalPlan(mode=mode, scale=scale)
    try:
        previous = None
        for number in range(5):
            with target.begin([ColorOps(clear=(0.25, 0.25, 0.25, 1.0))], DepthOps(), viewport=(0, 0, inside, inside)):
                pass
            if where == 'scene' and number == 2:
                _poke(colour, inside // 2, inside // 2, value)
            if where == 'history' and number == 2:
                _poke(previous, SIZE // 2, SIZE // 2, value)
            planned = plan.begin_frame(size=(SIZE, SIZE), fov=1.0, layout='one', scene=1)
            previous = resolve.resolve(colour, depth, planned, _view_projection())
            assert np.isfinite(_read_all(previous, SIZE)).all()
        assert _read_all(previous, SIZE)[..., :3] == pytest.approx(0.25, abs=2e-2)
    finally:
        resolve.release()
        for each in (target, colour, depth):
            each.delete()
