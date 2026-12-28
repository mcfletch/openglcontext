"""A shape that fails in the scatter draw is reported once for the run."""
import contextlib
import logging
from types import SimpleNamespace

import pytest

from OpenGLContext.passes import _flat, flateffects


class _Flat(_flat.FlatPass):
    viewport = (0, 0, 4, 4)
    projection = shader_program = None

    def applyLightGrid(self, *args):
        pass

    applyZones = applyLightGrid

    def recoverFromFailedDraw(self, shader):
        pass


class _Broken:
    def Render(self, mode):
        raise KeyError('a defect')


def nothing(*args, **named):
    pass


@pytest.mark.tolerates_failures
def test_reported_once(monkeypatch, caplog):
    monkeypatch.setattr(flateffects.render_state, 'set_viewport', lambda *box: None)
    flat = object.__new__(_Flat)
    flat.shader_program = SimpleNamespace(volume_scatter_supported=True, program=1, use=nothing,
                                          set_scatter_pass=nothing, set_matrices=nothing,
                                          bind_scatter_buffer=nothing)
    flat._scatter_buffer = SimpleNamespace(ensure_size=lambda width, height: True,
                                           begin=contextlib.nullcontext)
    record = (None, None, None, None, None, _Broken())
    with caplog.at_level(logging.ERROR):
        for _frame in range(3):
            flat.shaderRenderScatter([record])
    assert len(caplog.records) == 1
    assert [failure.count for failure in flat.failures.summary()] == [3]
