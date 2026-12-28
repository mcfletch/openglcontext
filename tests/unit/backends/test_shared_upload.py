"""GL work made on a thread of its own, through a context that shares the window's.

A buffer or a texture made on the upload thread is the same object on the
render thread, which then only binds it. Vertex arrays are not shared, so the
render thread makes those. These tests use a real offscreen context and read
what the other thread wrote back through the render thread's.
"""
import threading
import types

import numpy as np
import pytest

pytestmark = pytest.mark.usefixtures('desktop_gl')

pytest.importorskip('OpenGL.EGL', exc_type=ImportError)

from OpenGL import dispatch
from OpenGL.arrays.vbo import VBO
from OpenGL.GL import (
    GL_ARRAY_BUFFER, glBindBuffer, glIsBuffer,
)
from OpenGL.EGL.devices import devices

from OpenGLContext.render import immediate
from OpenGLContext import eglcontext
from OpenGLContext.gpuupload import UploadThread
from OpenGLContext.windowsystem.base import WindowSystem


@pytest.fixture
def context():
    if not devices():
        pytest.skip('no EGL device on this machine to make a context on')
    opened = eglcontext.EGLContext(size=(16, 16))
    try:
        yield opened
    finally:
        opened.close()


@pytest.fixture
def uploads(context):
    shared = context.windowsystem.sharedContext()
    assert shared is not None
    thread = UploadThread(shared, parent=context.windowsystem.glHandle())
    try:
        yield thread
    finally:
        thread.close()


def _read(buffer_name, count):
    glBindBuffer(GL_ARRAY_BUFFER, buffer_name)
    try:
        return np.frombuffer(immediate.read_buffer(GL_ARRAY_BUFFER, 0, count * 4), dtype=np.float32).copy()
    finally:
        glBindBuffer(GL_ARRAY_BUFFER, 0)


def test_a_buffer_made_on_the_upload_thread_holds_its_data_on_the_render_thread(context, uploads):
    data = np.arange(1000, dtype=np.float32)

    def make():
        vbo = VBO(data, usage='GL_STATIC_DRAW')
        vbo.bind()
        vbo.unbind()
        return vbo

    vbo = uploads.run(make)
    context.setCurrent()
    try:
        assert np.array_equal(_read(int(vbo), 1000), data)
    finally:
        context.unsetCurrent()


def test_the_job_runs_on_a_thread_other_than_the_caller(context, uploads):
    assert uploads.run(threading.get_ident) != threading.get_ident()


def test_the_buffer_is_deleted_from_the_render_thread(context, uploads):
    def make():
        vbo = VBO(np.zeros(16, np.float32), usage='GL_STATIC_DRAW')
        vbo.bind()
        vbo.unbind()
        return vbo

    vbo = uploads.run(make)
    context.setCurrent()
    try:
        name = int(vbo)
        assert glIsBuffer(name)
        vbo.delete()
        assert not glIsBuffer(name)
    finally:
        context.unsetCurrent()


def test_the_buffer_is_deleted_when_it_is_collected_on_the_render_thread(context, uploads):
    def make():
        vbo = VBO(np.zeros(16, np.float32), usage='GL_STATIC_DRAW')
        vbo.bind()
        vbo.unbind()
        return vbo

    vbo = uploads.run(make)
    context.setCurrent()
    try:
        name = int(vbo)
        del vbo
        assert not glIsBuffer(name)
    finally:
        context.unsetCurrent()


def test_both_threads_have_the_one_context_identity(context, uploads):
    context.setCurrent()
    try:
        render_identity = dispatch.context_identity()
    finally:
        context.unsetCurrent()
    assert uploads.run(dispatch.context_identity) is render_identity


def test_jobs_run_one_at_a_time_in_the_order_they_were_given(context, uploads):
    order = []
    threads = [threading.Thread(target=uploads.run, args=(lambda n=n: order.append(n),)) for n in range(5)]
    for thread in threads:
        thread.start()
        thread.join()
    assert order == [0, 1, 2, 3, 4]


def test_a_job_that_raises_raises_in_its_caller_and_the_thread_goes_on(context, uploads):
    def fail():
        raise KeyError('no such mesh')

    with pytest.raises(KeyError, match='no such mesh'):
        uploads.run(fail)
    assert uploads.run(lambda: 'still here') == 'still here'


def test_closing_ends_the_thread_and_is_harmless_twice(context, uploads):
    thread = uploads.thread
    uploads.close()
    uploads.close()
    assert not thread.is_alive()


def test_a_job_given_after_closing_is_refused(context, uploads):
    uploads.close()
    with pytest.raises(RuntimeError, match='closed'):
        uploads.run(lambda: None)


def test_a_window_system_that_cannot_share_says_so():
    assert WindowSystem.sharedContext(types.SimpleNamespace()) is None  # type: ignore[arg-type]  # the default reads nothing of self


def test_a_submitted_job_runs_without_the_caller_waiting_for_it(context, uploads):
    release = threading.Event()
    future = uploads.submit(lambda: release.wait(5) and 'done')
    assert not future.done()
    release.set()
    assert future.result(timeout=5) == 'done'


def test_a_submitted_job_that_raises_gives_its_future_the_exception(context, uploads):
    def fail():
        raise KeyError('no such mesh')

    future = uploads.submit(fail)
    with pytest.raises(KeyError, match='no such mesh'):
        future.result(timeout=5)


def test_a_job_submitted_after_closing_is_refused_by_name(context, uploads):
    from OpenGLContext.gpuupload import UploadThreadClosed

    uploads.close()
    with pytest.raises(UploadThreadClosed):
        uploads.submit(lambda: None)
