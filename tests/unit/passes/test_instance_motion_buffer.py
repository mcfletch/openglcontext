"""The texel buffer an instanced group's previous modelviews are read from (GL)."""
import numpy as np
from OpenGL import GL

from OpenGLContext.passes.instancemotion import INSTANCE_MOTION_UNIT, MATRIX_BYTES, InstanceMotionBuffer


def matrices(count, start=0.0):
    out = np.tile(np.identity(4, dtype=np.float32), (count, 1, 1))
    out[:, 3, 0] = start + np.arange(count)
    return out


def held(buffer, count):
    return np.frombuffer(buffer.buffer.read(0, count * MATRIX_BYTES), dtype=np.float32).reshape(count, 4, 4)


def test_groups_in_a_frame_follow_one_another(gl_context):
    buffer = InstanceMotionBuffer()
    first = buffer.write(1, matrices(3))
    second = buffer.write(1, matrices(2, start=10.0))
    assert (first, second) == (0, 3)
    assert held(buffer, 5)[:, 3, 0].tolist() == [0.0, 1.0, 2.0, 10.0, 11.0]
    buffer.release()


def test_a_new_frame_starts_again_from_the_front(gl_context):
    buffer = InstanceMotionBuffer()
    buffer.write(1, matrices(3))
    assert buffer.write(2, matrices(2, start=5.0)) == 0
    assert held(buffer, 2)[:, 3, 0].tolist() == [5.0, 6.0]
    buffer.release()


def test_a_frame_with_more_than_the_buffer_holds_grows_it(gl_context):
    buffer = InstanceMotionBuffer()
    start = buffer.capacity
    buffer.write(1, matrices(start))
    base = buffer.write(1, matrices(4, start=500.0))
    assert base == start
    assert buffer.capacity >= start + 4
    assert held(buffer, start + 4)[start:, 3, 0].tolist() == [500.0, 501.0, 502.0, 503.0]
    buffer.release()


def test_a_group_past_the_limit_is_not_written(gl_context):
    buffer = InstanceMotionBuffer(limit=16 * 4)
    assert buffer.limit == 16
    assert buffer.write(1, matrices(10)) == 0
    assert buffer.write(1, matrices(10)) is None
    assert buffer.cursor == 10
    buffer.release()


def test_the_texture_is_bound_to_its_unit_and_reads_the_matrices(gl_context):
    buffer = InstanceMotionBuffer()
    buffer.write(1, matrices(2, start=7.0))
    GL.glActiveTexture(GL.GL_TEXTURE0 + INSTANCE_MOTION_UNIT)
    bound = GL.glGetIntegerv(GL.GL_TEXTURE_BINDING_BUFFER)
    GL.glActiveTexture(GL.GL_TEXTURE0)
    assert int(bound) == buffer.texture.id
    buffer.release()
    assert not GL.glIsBuffer(buffer.buffer.id)
    assert not GL.glIsTexture(buffer.texture.id)
