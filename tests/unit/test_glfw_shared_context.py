"""The context GLFW makes to share a window's objects with an upload thread.

A buffer made on the upload thread's context is the same object on the thread
that owns the window. Skipped where GLFW makes no window here.
"""
import numpy as np
import pytest

glfw = pytest.importorskip('glfw')

from OpenGL import dispatch
from OpenGL.arrays.vbo import VBO
from OpenGL.GL import GL_ARRAY_BUFFER, glBindBuffer, glIsBuffer

from OpenGLContext.renderapi import glcompat
from OpenGLContext import contextresources
from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.gpuupload import UploadThread
from OpenGLContext.testing import glcontext
from OpenGLContext.windowsystem.glfw import GLFWSharedContext


@pytest.fixture
def window(gl_context):
    if glcontext.windowing() != 'glfw':
        pytest.skip('this test is about GLFW windows')
    return gl_context


@pytest.fixture
def uploads(window):
    shared = GLFWSharedContext(ContextDefinition(), window)
    thread = UploadThread(shared, parent=contextresources.current_handle())
    try:
        yield thread
    finally:
        thread.close()


def _make(count):
    def make():
        vbo = VBO(np.arange(count, dtype=np.float32), usage='GL_STATIC_DRAW')
        vbo.bind()
        vbo.unbind()
        return vbo
    return make


def test_a_buffer_made_on_the_upload_thread_holds_its_data_on_the_window_thread(uploads):
    vbo = uploads.run(_make(500))
    glBindBuffer(GL_ARRAY_BUFFER, int(vbo))
    data = np.frombuffer(glcompat.read_buffer(GL_ARRAY_BUFFER, 0, 2000), dtype=np.float32)
    glBindBuffer(GL_ARRAY_BUFFER, 0)
    assert np.array_equal(data, np.arange(500, dtype=np.float32))


def test_the_buffer_is_deleted_from_the_window_thread(uploads):
    vbo = uploads.run(_make(16))
    name = int(vbo)
    assert glIsBuffer(name)
    vbo.delete()
    assert not glIsBuffer(name)


def test_both_threads_have_the_one_context_identity(uploads):
    assert uploads.run(dispatch.context_identity) is dispatch.context_identity()


def test_the_window_survives_the_upload_thread_closing(uploads):
    uploads.close()
    assert glfw.get_current_context() is not None
