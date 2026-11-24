"""A frame ends with the pipeline cache's ``before_change`` hook cleared.

The hook is the program's ``flushDraws``, which holds the program and so the pass.  The cache belongs
to the context's activation, which a thread keeps after the frame; a hook left on it keeps the
program reachable.
"""
import pytest

from OpenGLContext.render import state as render_state
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import scene_context

from tests.unit import test_es_parity as parity


@pytest.fixture(params=['gl', 'gles'])
def context(request):
    reason = api_unavailable(request.param)
    if reason:
        pytest.skip(reason)
    with scene_context(
            [parity.sun(), basenodes.Shape(geometry=basenodes.Sphere(radius=1.0))],
            size=(32, 32), api=request.param) as context:
        yield context


def test_a_drawn_frame_leaves_no_hook_on_the_cache(context):
    context.setCurrent()
    try:
        context.OnDraw(force=1)
        assert render_state.cache().before_change is None
    finally:
        context.unsetCurrent()


def test_a_frame_that_raises_leaves_no_hook_either(context, monkeypatch):
    context.setCurrent()
    try:
        context.OnDraw(force=1)
        passing = context.drawingPass()

        def render(ctx, mode):
            passing.pipeline.before_change = lambda: None
            raise RuntimeError('the frame failed')

        monkeypatch.setattr(passing, 'Render', render)
        with pytest.raises(RuntimeError, match='the frame failed'):
            passing(context)
        assert render_state.cache().before_change is None
    finally:
        context.unsetCurrent()
