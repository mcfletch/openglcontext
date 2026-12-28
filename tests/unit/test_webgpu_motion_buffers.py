"""The buffers of the motion pass are written once for the spans of instances that follow one another."""
from OpenGLContext.passes.device.motionstage import DeviceMotion  # noqa: E402 after the skip
from OpenGLContext.passes.device import motionbuffers


class _Buffer:
    def __init__(self, size):
        self.size = size
        self.writes = []

    def write(self, data, offset=0):
        self.writes.append((offset, bytes(data)))


class _Device:
    def create_buffer(self, usage, size):
        return _Buffer(size)


def matrices(count, fill):
    return bytes([fill]) * (count * motionbuffers.MATRIX_BYTES)


def test_spans_that_follow_one_another_are_one_write():
    buffers = motionbuffers.MotionBuffers(_Device())
    buffers.write_instances([(0, matrices(1, 1)), (1, matrices(2, 2)), (3, matrices(1, 3))])
    (write,) = buffers._instances.writes
    assert write == (0, matrices(1, 1) + matrices(2, 2) + matrices(1, 3))


def test_spans_with_a_gap_between_them_are_written_where_they_are():
    buffers = motionbuffers.MotionBuffers(_Device())
    buffers.write_instances([(0, matrices(1, 1)), (1, matrices(1, 2)), (5, matrices(1, 3))])
    assert buffers._instances.writes == [(0, matrices(1, 1) + matrices(1, 2)), (5 * motionbuffers.MATRIX_BYTES, matrices(1, 3))]
    assert buffers._instances.size >= 6 * motionbuffers.MATRIX_BYTES


def test_spans_out_of_order_are_written_where_they_are():
    buffers = motionbuffers.MotionBuffers(_Device())
    buffers.write_instances([(2, matrices(1, 2)), (0, matrices(1, 1))])
    assert sorted(buffers._instances.writes) == [(0, matrices(1, 1)), (2 * motionbuffers.MATRIX_BYTES, matrices(1, 2))]


def test_the_motion_draw_of_an_instanced_draw_names_the_static_its_colour_draw_does():
    """A draw with a token is recorded with the plan made for its static; one with none is bound by itself."""
    import numpy as np

    from OpenGLContext.passes.device.devicepass import DevicePass
    from OpenGLContext.passes.device.framedraws import Draw

    group = Draw(None, b'', None, 'none', 'ccw', False, 0.0)
    group.instanced, group.instances, group.token = True, 2, object()
    group.movers = motionbuffers.Movers([object(), object()], np.tile(np.eye(4), (2, 1, 1)), [None, None])
    made = DeviceMotion.instanced_motion_draw(group, np.tile(np.eye(4), (2, 1, 1)), np.eye(4))
    assert made.token is group.token


def test_the_records_of_a_motion_draw_worked_out_with_those_of_other_groups_are_those_it_works_out_alone():
    import numpy as np

    from OpenGLContext.passes.device.devicepass import DevicePass
    from OpenGLContext.passes.device.framedraws import Draw

    random = np.random.default_rng(3)
    then = random.normal(size=(5, 4, 4))
    camera = random.normal(size=(4, 4))
    group = Draw(None, b'', None, 'none', 'ccw', False, 0.0)
    group.instanced, group.instances, group.token = True, 3, object()
    group.movers = motionbuffers.Movers([object()] * 3, np.eye(4)[None].repeat(3, 0), [None] * 3)
    alone = DeviceMotion.instanced_motion_draw(group, then[1:4], camera)
    together = np.ascontiguousarray(np.matmul(then, camera), dtype=np.float32)
    assert DeviceMotion.instanced_motion_draw(group, then[1:4], camera, together[1:4].tobytes()).before == alone.before
