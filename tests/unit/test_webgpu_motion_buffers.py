"""The buffers of the motion pass are written once for the spans of instances that follow one another."""
from OpenGLContext.passes import webgpumotion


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
    return bytes([fill]) * (count * webgpumotion.MATRIX_BYTES)


def test_spans_that_follow_one_another_are_one_write():
    buffers = webgpumotion.MotionBuffers(_Device())
    buffers.write_instances([(0, matrices(1, 1)), (1, matrices(2, 2)), (3, matrices(1, 3))])
    (write,) = buffers._instances.writes
    assert write == (0, matrices(1, 1) + matrices(2, 2) + matrices(1, 3))


def test_spans_with_a_gap_between_them_are_written_where_they_are():
    buffers = webgpumotion.MotionBuffers(_Device())
    buffers.write_instances([(0, matrices(1, 1)), (1, matrices(1, 2)), (5, matrices(1, 3))])
    assert buffers._instances.writes == [(0, matrices(1, 1) + matrices(1, 2)), (5 * webgpumotion.MATRIX_BYTES, matrices(1, 3))]
    assert buffers._instances.size >= 6 * webgpumotion.MATRIX_BYTES


def test_spans_out_of_order_are_written_where_they_are():
    buffers = webgpumotion.MotionBuffers(_Device())
    buffers.write_instances([(2, matrices(1, 2)), (0, matrices(1, 1))])
    assert sorted(buffers._instances.writes) == [(0, matrices(1, 1)), (2 * webgpumotion.MATRIX_BYTES, matrices(1, 2))]
