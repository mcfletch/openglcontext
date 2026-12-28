"""Deferred transparent-shape rendering.

`Shape.Render` calls `mode.addTransparent(self)` and returns without drawing when
a shape statically classed opaque turns out transparent at render time. That
method was a silent no-op, so the shape simply vanished for the frame. It now
records the shape (with its modelview matrix and path) and the transparent pass
replays it via `RenderTransparent`.

The drain sets blend and depth state through the pass's pipeline cache and loads
each shape's matrix through its backend's fixed-function verbs.  Both are
replaced here by recorders, so the bookkeeping (record, replay, clear) is
checked without a GL context.
"""
import pytest
from types import SimpleNamespace

from OpenGLContext.passes._flat import FlatPass


class _RecordingPipeline:
    """Stands in for the pass's pipeline state cache"""

    def __init__(self):
        self.blend = []
        self.depth = []

    def set_blend(self, state):
        self.blend.append(state)

    def set_depth(self, state):
        self.depth.append(state)


def _bare_pass():
    """A pass with no context: recorders in place of its pipeline and its matrix verbs"""
    fp = FlatPass.__new__(FlatPass)
    fp._deferredTransparent = []
    fp.pipeline = _RecordingPipeline()
    fp.loaded = []
    fp.__dict__['compat'] = SimpleNamespace(load_matrix=fp.loaded.append)
    return fp


class TestAddTransparent:
    def test_records_shape_with_matrix_and_path(self):
        fp = _bare_pass()
        fp.matrix = 'MV'
        fp.renderPath = 'PATH'
        shape = object()
        fp.addTransparent(shape)
        assert fp._deferredTransparent == [('MV', 'PATH', shape)]

    def test_lazy_inits_when_unset(self):
        fp = FlatPass.__new__(FlatPass)   # no _deferredTransparent yet
        fp.matrix = None
        fp.renderPath = None
        fp.addTransparent(object())
        assert len(fp._deferredTransparent) == 1


class TestDrain:
    def test_replays_each_deferred_shape_then_clears(self):
        calls = []

        class Shape:
            def __init__(self, tag):
                self.tag = tag

            def RenderTransparent(self, *_args, **_named):
                calls.append(self.tag)

        fp = _bare_pass()
        fp._deferredTransparent = [('M1', 'P1', Shape('a')), ('M2', 'P2', Shape('b'))]
        fp._renderDeferredTransparent()

        assert calls == ['a', 'b']
        assert fp.loaded == ['M1', 'M2'], "each shape is drawn with the matrix it was recorded with"
        assert fp.pipeline.blend[-1] is None, "blending is switched off again after the drain"
        assert fp._deferredTransparent == [], "deferred list must be cleared after draining"

    def test_empty_drain_is_noop(self):
        fp = _bare_pass()
        fp._renderDeferredTransparent()   # must not raise
        assert fp._deferredTransparent == []

    @pytest.mark.tolerates_failures
    def test_one_failing_shape_does_not_abort_the_rest(self):
        drawn = []

        class Boom:
            def RenderTransparent(self, *_args, **_named):
                raise RuntimeError("bad shape")

        class Ok:
            def RenderTransparent(self, *_args, **_named):
                drawn.append(True)

        fp = _bare_pass()
        fp._deferredTransparent = [('M', 'P', Boom()), ('M', 'P', Ok())]
        fp._renderDeferredTransparent()
        assert drawn == [True]
        assert fp._deferredTransparent == []
