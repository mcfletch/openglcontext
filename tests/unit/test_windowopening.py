"""Opening a window system, and the APIs tried where one is unavailable, with no window."""

import logging

import pytest

from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.render.device import APIUnavailable
from OpenGLContext.renderapi import contexts
from OpenGLContext.windowopening import WindowOpening


class Recorder:
    """``open_for`` and ``discard`` that record, and refuse the APIs in ``refused``."""

    def __init__(self, refused=()):
        self.refused = dict(refused)
        self.tried = []
        self.discarded = 0

    def open_for(self, definition, parent=None):
        self.tried.append(str(definition.api))
        if str(definition.api) in self.refused:
            raise self.refused[str(definition.api)]
        return True

    def discard(self):
        self.discarded += 1


@pytest.fixture(autouse=True)
def reports():
    contexts.forget_reports()


def opening(definition, recorder, **named):
    return WindowOpening(definition, recorder.open_for, recorder.discard, **named)


def test_a_named_api_with_no_fallback_raises_its_own_error():
    recorder = Recorder({'gl': OSError('no driver')})
    with pytest.raises(OSError, match='no driver'):
        opening(ContextDefinition(api='gl'), recorder).open()
    assert recorder.tried == ['gl'] and recorder.discarded == 0


def test_the_next_api_is_opened_and_named_in_the_definition():
    definition = ContextDefinition(api='vulkan', apiFallback=['gl'])
    recorder = Recorder({'vulkan': APIUnavailable('no device')})
    assert opening(definition, recorder).open()
    assert recorder.tried == ['vulkan', 'gl'] and recorder.discarded == 1
    assert str(definition.api) == 'gl'


def test_an_error_that_is_not_unavailability_is_raised():
    definition = ContextDefinition(api='vulkan', apiFallback=['gl'])
    recorder = Recorder({'vulkan': KeyError('a defect')})
    with pytest.raises(KeyError):
        opening(definition, recorder).open()


def test_every_reason_is_given_where_none_opens():
    definition = ContextDefinition(api='vulkan', apiFallback=['gl'])
    recorder = Recorder({'vulkan': APIUnavailable('no device'), 'gl': APIUnavailable('no display')})
    with pytest.raises(APIUnavailable, match='vulkan: no device; gl: no display'):
        opening(definition, recorder).open()


def test_an_unnamed_api_falls_back_to_gl_and_says_why_once(monkeypatch, caplog):
    monkeypatch.setattr(contexts, 'by_default', lambda definition: True)
    monkeypatch.setattr(contexts, 'unfit_by_default', lambda api: 'a CPU rasteriser')
    for _ in range(2):
        recorder = Recorder()
        with caplog.at_level(logging.WARNING):
            opening(ContextDefinition(api='vulkan'), recorder).open()
        assert recorder.tried == ['gl']
    assert sum('a CPU rasteriser' in record.getMessage() for record in caplog.records) == 1
