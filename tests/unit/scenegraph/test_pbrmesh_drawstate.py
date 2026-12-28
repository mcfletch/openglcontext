"""Draw-state decisions for PBRMesh: which meshes cull, and how little GL state
churns between draws that want the same thing.

No real GL context: the entry points the shared cull-state helper calls are
monkeypatched to record calls.  The helper lives with the rest of the instanced
draw state in :mod:`OpenGLContext.passes.instancing`, because a node asking for
a winding and the pass remembering what GL has are two halves of one thing."""
import types

import numpy as np
import pytest
from OpenGL import GL

from OpenGLContext.backends.common.state import GLStateCache
from OpenGLContext.passes import instancing
from OpenGLContext.render.device import CullMode, FrontFace
from OpenGLContext.scenegraph import pbrmesh
from OpenGLContext.scenegraph.pbrmesh import PBRMesh


class _Api:
    """A binding that records the calls the state cache makes and holds no context: its constants are desktop GL's."""

    def __init__(self, calls):
        self._calls = calls

    def __getattr__(self, name):
        if name.startswith('gl'):
            return lambda *args: self._calls.append((name, *args))
        return getattr(GL, name)


class _GLRec:
    """The calls a state cache over a recording binding made."""

    def __init__(self):
        self.calls = []
        self.cache = GLStateCache(_Api(self.calls))

    def kinds(self, name):
        return [call[1:] for call in self.calls if call[0] == name]


class FakeMode:
    shader_mode = True
    shadow_pass = False

    def __init__(self, matrix=None, rec=None):
        self.matrix = np.eye(4) if matrix is None else matrix
        self.shader_program = types.SimpleNamespace(pipeline=(rec or _GLRec()).cache)


def _mesh():
    return PBRMesh(positions=np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], 'f'), solid=True)


class TestWantsCull:
    def test_solid_mesh_culls_by_default(self):
        assert _mesh()._wants_cull(FakeMode()) is True

    def test_non_solid_mesh_disables_cull(self):
        m = PBRMesh(positions=np.zeros((3, 3), 'f'), solid=False)
        assert m._wants_cull(FakeMode()) is False

    def test_shadow_pass_disables_cull(self):
        mode = FakeMode()
        mode.shadow_pass = True
        assert _mesh()._wants_cull(mode) is False


class TestStateChurn:
    def test_repeated_same_state_issues_calls_once(self):
        rec = _GLRec()
        m = _mesh()
        mode = FakeMode(rec=rec)
        m._apply_draw_state(mode)
        n_after_first = len(rec.calls)
        m._apply_draw_state(mode)   # identical state -> no new GL calls (4.3)
        assert len(rec.calls) == n_after_first
        assert n_after_first > 0    # first call did set winding + cull

    def test_winding_change_reissued(self):
        rec = _GLRec()
        m = _mesh()
        mode = FakeMode(rec=rec)
        m._apply_draw_state(mode)                      # CCW (identity det>0)
        mirror = np.diag([-1.0, 1.0, 1.0, 1.0])        # det<0 -> CW
        mode.matrix = mirror
        m._apply_draw_state(mode)
        fronts = rec.kinds('glFrontFace')
        assert len(fronts) == 2 and fronts[0] != fronts[1]

    def test_reset_restores_ccw_and_culling(self):
        rec = _GLRec()
        m = _mesh()
        mode = FakeMode(np.diag([-1.0, 1.0, 1.0, 1.0]), rec)   # CW winding
        m._apply_draw_state(mode)
        PBRMesh.reset_draw_state(mode)
        assert (GL.GL_CCW,) in rec.kinds('glFrontFace')     # winding restored
        snapshot = rec.cache.snapshot()
        assert snapshot.front_face is FrontFace.CCW and snapshot.cull is CullMode.BACK

    def test_reset_reenables_culling_if_left_disabled(self):
        rec = _GLRec()
        mode = FakeMode(rec=rec)
        m = PBRMesh(positions=np.zeros((3, 3), 'f'), solid=False)  # disables cull
        m._apply_draw_state(mode)
        assert rec.cache.snapshot().cull is CullMode.NONE
        PBRMesh.reset_draw_state(mode)
        assert rec.cache.snapshot().cull is CullMode.BACK
        assert (GL.GL_CULL_FACE,) in rec.kinds('glEnable')


class _FakeContext:
    """Stand-in for the render context that carries the pending-delete queue."""


class TestFinalizerNeverTouchesGL:
    """3.3: _MeshGPU.__del__ must not call glDeleteVertexArrays -- GC can run it
    with no current context (leak) or a different context current (deleting an
    unrelated live VAO). It hands the id to a per-context queue instead, drained
    by the pass while the right context is current."""

    def _gpu(self, vao, queue):
        gpu = pbrmesh._MeshGPU.__new__(pbrmesh._MeshGPU)   # skip GL-touching __init__
        gpu.vao = vao
        gpu._pending_deletes = queue
        return gpu

    def test_del_enqueues_instead_of_deleting(self, monkeypatch):
        deleted = []
        monkeypatch.setattr(pbrmesh.resources, 'delete_vertex_arrays', deleted.extend)
        queue = []
        gpu = self._gpu(7, queue)
        gpu.__del__()
        assert deleted == []          # no GL from the finalizer
        assert queue == [7]           # id handed to the per-context queue

    def test_del_without_queue_is_silent(self, monkeypatch):
        deleted = []
        monkeypatch.setattr(pbrmesh.resources, 'delete_vertex_arrays', deleted.extend)
        gpu = self._gpu(9, None)
        gpu.__del__()                 # no queue attached -> nothing happens, no crash
        assert deleted == []

    def test_flush_deletes_queued_ids_once(self, monkeypatch):
        deleted = []
        monkeypatch.setattr(pbrmesh.resources, 'delete_vertex_arrays', deleted.extend)
        ctx = _FakeContext()
        mode = FakeMode()
        mode.context = ctx
        queue = PBRMesh._pending_delete_queue(mode)
        queue.extend([3, 4, 5])
        PBRMesh.flush_pending_deletes(mode)
        assert sorted(deleted) == [3, 4, 5]
        deleted.clear()
        PBRMesh.flush_pending_deletes(mode)   # idempotent: queue now empty
        assert deleted == []

    def test_queue_is_per_context(self):
        mode_a = FakeMode()
        mode_a.context = _FakeContext()
        mode_b = FakeMode()
        mode_b.context = _FakeContext()
        qa = PBRMesh._pending_delete_queue(mode_a)
        qb = PBRMesh._pending_delete_queue(mode_b)
        assert qa is not qb
        # same context -> same queue
        assert PBRMesh._pending_delete_queue(mode_a) is qa


class TestDefensiveTeardown:
    """The GL-teardown paths swallow driver/attribute failures so a bad frame can
    never crash the app. Each guard is provoked with a failing collaborator."""

    def _bare_gpu(self, vao=1):
        gpu = pbrmesh._MeshGPU.__new__(pbrmesh._MeshGPU)   # skip GL-touching __init__
        gpu.vao = vao
        gpu._instance_vao = None
        return gpu

    def test_release_swallows_delete_failure(self, monkeypatch):
        monkeypatch.setattr(pbrmesh.resources, 'delete_vertex_arrays',
                            lambda *_a: (_ for _ in ()).throw(RuntimeError("bad ctx")))
        gpu = self._bare_gpu()
        gpu.release()                       # exception is caught
        assert gpu.vao == 0                 # slot still cleared

    def test_finalizer_swallows_enqueue_failure(self):
        class _BadQueue:
            def append(self, _v):
                raise RuntimeError("queue is full")

        gpu = self._bare_gpu(vao=7)
        gpu._pending_deletes = _BadQueue()
        gpu.__del__()                       # append raises -> swallowed, no crash
        assert gpu.vao == 0

    def test_pending_queue_falls_back_when_context_is_unwritable(self):
        class _Slotted:
            __slots__ = ()                  # setattr of the queue attr will fail

        mode = FakeMode()
        mode.context = _Slotted()
        assert PBRMesh._pending_delete_queue(mode) == []   # can't stash -> empty list

    def test_flush_swallows_delete_failure(self, monkeypatch):
        monkeypatch.setattr(pbrmesh.resources, 'delete_vertex_arrays',
                            lambda *_a: (_ for _ in ()).throw(RuntimeError("bad ctx")))
        mode = FakeMode()
        mode.context = _FakeContext()
        queue = PBRMesh._pending_delete_queue(mode)
        queue.append(11)
        PBRMesh.flush_pending_deletes(mode)   # delete raises -> caught
        assert queue == []                    # queue still drained


if __name__ == '__main__':
    raise SystemExit(pytest.main([__file__, '-v']))
