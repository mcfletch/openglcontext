"""A blocking pick resolve reads its texels only once the GPU has finished the copy.

``_resolveBatch(block=True)`` waits for the read.  The read waits on its fence in slices of a
second, and a fence still running when one slice expires is waited on again, because on a loaded
machine the copy can take longer than any one slice and the click is still owed.  A wait that fails,
or a fence that never signals within the limit, drops the batch rather than dispatching the zero ids
an unwritten buffer holds.  The fence calls are stubbed on the binding so no context is needed.
"""
import numpy as np
import pytest
from OpenGL import GL

from OpenGLContext.backends.common import targets as common_targets
from OpenGLContext.passes.selection import SelectionMixin


def _statuses(monkeypatch, *statuses):
    """Have each fence wait answer the next of ``statuses``, the last repeating."""
    calls = []

    def wait(*_a, **_k):
        calls.append(1)
        return statuses[min(len(calls), len(statuses)) - 1]
    monkeypatch.setattr(GL, 'glClientWaitSync', wait)
    monkeypatch.setattr(GL, 'glDeleteSync', lambda _sync: None)
    return calls


def _fence():
    api = GL
    fence = common_targets.Fence.__new__(common_targets.Fence)
    fence._api, fence._sync = api, object()
    return fence


class _Buffer:
    def __init__(self):
        self.reads = 0

    def read(self, offset, size):
        self.reads += 1
        return bytes(size)


class _Target:
    def _give_buffer(self, buffer):
        pass


def _read(buffer):
    return common_targets.PointRead(_Target(), _fence(), [(buffer, 'byte', 1), (None, 'far', 1)])


class TestFenceStatus:
    def test_a_signalled_read_is_taken(self, monkeypatch):
        _statuses(monkeypatch, GL.GL_ALREADY_SIGNALED)
        buffer = _Buffer()
        ids, depth = _read(buffer).result()
        assert buffer.reads == 1 and ids.shape == (1, 4) and depth.tolist() == [[1.0]]

    def test_a_fence_still_running_is_waited_for(self, monkeypatch):
        """A slice expiring is a busy GPU, not a lost readback."""
        calls = _statuses(monkeypatch, GL.GL_TIMEOUT_EXPIRED, GL.GL_TIMEOUT_EXPIRED, GL.GL_ALREADY_SIGNALED)
        buffer = _Buffer()
        _read(buffer).result()
        assert buffer.reads == 1 and len(calls) == 3

    def test_a_failed_wait_drops_the_read_without_taking_it(self, monkeypatch):
        calls = _statuses(monkeypatch, GL.GL_WAIT_FAILED)
        buffer = _Buffer()
        with pytest.raises(TimeoutError):
            _read(buffer).result()
        assert buffer.reads == 0 and len(calls) == 1      # a failed wait is not retried

    def test_a_fence_that_never_signals_is_dropped_at_the_limit(self, monkeypatch):
        calls = _statuses(monkeypatch, GL.GL_TIMEOUT_EXPIRED)
        monkeypatch.setattr(common_targets, '_READ_TIMEOUT', 0.05)
        buffer = _Buffer()
        with pytest.raises(TimeoutError):
            _read(buffer).result()
        assert buffer.reads == 0 and calls

    def test_a_read_that_timed_out_is_released(self, monkeypatch):
        _statuses(monkeypatch, GL.GL_WAIT_FAILED)
        read = _read(_Buffer())
        with pytest.raises(TimeoutError):
            read.result()
        assert read.ready() is True

    def test_the_resolve_drops_a_batch_whose_read_times_out(self, monkeypatch):
        _statuses(monkeypatch, GL.GL_WAIT_FAILED)
        dispatched = []
        selection = SelectionMixin.__new__(SelectionMixin)
        selection._dispatchPickEvent = lambda *a, **k: dispatched.append(a)
        batch = {'read': _read(_Buffer()), 'n': 1, 'events': [object()], 'inb': [True], 'samples': [(0, 0)],
                 'id_map': {}, 'resolvers': [None]}
        selection._resolveBatch(None, batch, block=True)
        assert dispatched == []

    def test_ids_are_the_texels_read_little_endian(self, monkeypatch):
        _statuses(monkeypatch, GL.GL_ALREADY_SIGNALED)
        buffer = _Buffer()
        buffer.read = lambda offset, size: bytes([1, 2, 3, 0]) if size == 4 else bytes(size)
        ids, _depth = _read(buffer).result()
        assert int(np.ascontiguousarray(ids).view('<u4')[0, 0]) == 1 | (2 << 8) | (3 << 16)
