"""The upload thread a context owns for the loaders that make its buffers and textures.

Off unless the definition's ``drawing.backgroundUploads`` is set. Where it is set and
the window system can share, the first ask makes the thread and every ask
after answers it; the context closes it before its window goes.
"""
import threading

import pytest

# desktop GL is what this module reads and counts
pytestmark = pytest.mark.usefixtures('desktop_gl')

pytest.importorskip('OpenGL.EGL', exc_type=ImportError)

from OpenGL.EGL.devices import devices

from OpenGLContext import eglcontext
from OpenGLContext.contextdefinition import ContextDefinition


@pytest.fixture
def make():
    if not devices():
        pytest.skip('no EGL device on this machine to make a context on')
    made = []

    def build(**definition):
        context = eglcontext.EGLContext(size=(16, 16), **definition)
        made.append(context)
        return context

    yield build
    for context in made:
        context.close()


def test_the_definition_leaves_background_uploads_off_by_default():
    assert not ContextDefinition().drawing.backgroundUploads


def test_there_is_no_upload_thread_unless_the_definition_asks_for_one(make):
    assert make().uploadThread() is None


def test_a_definition_that_asks_for_one_gets_it(make):
    context = make(drawing={'backgroundUploads': True})
    uploads = context.uploadThread()
    assert uploads is not None
    assert uploads.run(threading.get_ident) != threading.get_ident()


def test_every_ask_answers_the_same_thread(make):
    context = make(drawing={'backgroundUploads': True})
    assert context.uploadThread() is context.uploadThread()


def test_closing_the_context_ends_the_thread(make):
    context = make(drawing={'backgroundUploads': True})
    uploads = context.uploadThread()
    context.close()
    assert not uploads.thread.is_alive()


def test_a_window_released_on_its_own_ends_the_thread_first(make):
    """A main loop that ends releases the window with no word to the context: the thread's names go to the window while it is there."""
    context = make(drawing={'backgroundUploads': True})
    uploads = context.uploadThread()
    context.windowsystem.release()
    assert not uploads.thread.is_alive()


def test_a_window_system_that_cannot_share_gives_none(make, monkeypatch):
    context = make(drawing={'backgroundUploads': True})
    monkeypatch.setattr(context.windowsystem, 'sharedContext', lambda: None)
    assert context.uploadThread() is None


def test_a_context_that_cannot_be_made_gives_none_and_says_so_once(make, monkeypatch, caplog):
    context = make(drawing={'backgroundUploads': True})

    def refuse():
        raise RuntimeError('no shared contexts here')

    monkeypatch.setattr(context.windowsystem, 'sharedContext', refuse)
    with caplog.at_level('WARNING', logger='OpenGLContext.context'):
        assert context.uploadThread() is None
        assert context.uploadThread() is None
    assert [record.getMessage() for record in caplog.records if 'uploads' in record.getMessage().lower()] == [
        'Uploads from a thread of its own are not available: no shared contexts here']


def _unbound(context):
    """Leave the thread with no GL context bound, as a loop that lets its context go does"""
    from OpenGL import EGL

    system = context.windowsystem
    EGL.eglMakeCurrent(system.display, EGL.EGL_NO_SURFACE, EGL.EGL_NO_SURFACE, EGL.EGL_NO_CONTEXT)


def test_the_thread_made_with_no_context_bound_shares_its_objects(make):
    from OpenGL import dispatch

    context = make(drawing={'backgroundUploads': True})
    _unbound(context)
    uploads = context.uploadThread()
    context.windowsystem.makeCurrent()
    assert uploads.run(dispatch.context_identity) is dispatch.context_identity()


def test_the_environment_asks_for_one_where_the_definition_does_not(make, monkeypatch):
    monkeypatch.setenv('OPENGLCONTEXT_BACKGROUND_UPLOADS', '1')
    assert make().uploadThread() is not None


def test_a_definition_that_says_no_outranks_the_environment(make, monkeypatch):
    monkeypatch.setenv('OPENGLCONTEXT_BACKGROUND_UPLOADS', '1')
    assert make(drawing={'backgroundUploads': False}).uploadThread() is None
