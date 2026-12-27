"""A WebGPU device made while a GLX context is current (GL, WebGPU).

In a child process: wgpu's OpenGL backend aborts the process it fails in.
"""
import os
import subprocess
import sys

import pytest

pytest.importorskip('wgpu')
pytest.importorskip('glfw')

#: Make a device in one window and again in a second, collecting the adapters in between.
CHILD = """
import gc
from OpenGLContext.renderapi.webgpu import glbackend
from OpenGLContext.render.device import DeviceUnavailable
from OpenGLContext.renderapi.webgpu.device import WebGPUDevice
from OpenGLContext.testing.glcontext import GLUnavailable, hidden_window

try:
    for _window in range(2):
        with hidden_window():
            if not glbackend.glx_is_current():
                print('no GLX context here')
                break
            try:
                WebGPUDevice.create('software').close()
            except DeviceUnavailable as err:
                print('refused:', err)
            gc.collect()
            assert glbackend.glx_is_current()
except GLUnavailable as err:
    print('no GLX context here:', err)
gc.collect()
print('survived')
"""


#: Release, with a GLX context current, the OpenGL adapters found each way the engine finds one.
RELEASING = """
import gc
import wgpu
from OpenGLContext.renderapi.webgpu import glbackend, presentable
from OpenGLContext.testing.glcontext import GLUnavailable, hidden_window

try:
    with hidden_window():
        held = glbackend.glx_is_current()
        if not held:
            print('no GLX context here')
        elif {how!r} == 'enumerated':
            adapters = glbackend.enumerate_adapters(wgpu)
        else:
            adapters = [presentable.request_for(None, 'OpenGL', False, 'low-power')]
            print(adapters[0].info['backend_type'] if adapters[0] else 'no OpenGL adapter here')
        adapters = None
        gc.collect()
        assert held == bool(glbackend.glx_is_current())
except GLUnavailable as err:
    print('no GLX context here:', err)
print('survived')
"""


@pytest.mark.parametrize('how', ['enumerated', 'requested for a window'])
def test_an_opengl_adapter_that_is_dropped_leaves_the_process_running(how):
    child = RELEASING.format(how=how)
    completed = subprocess.run([sys.executable, '-c', child], capture_output=True, text=True, check=False, timeout=120)
    assert completed.returncode == 0, completed.stderr[-4000:]
    for reason in ('no GLX context here', 'no OpenGL adapter here'):
        if reason in completed.stdout:
            pytest.skip(reason)
    assert 'survived' in completed.stdout


def test_the_process_survives_and_keeps_its_context():
    completed = subprocess.run([sys.executable, '-c', CHILD], capture_output=True, text=True, check=False, timeout=120)
    assert completed.returncode == 0, completed.stderr[-4000:]
    if 'no GLX context here' in completed.stdout:
        pytest.skip('this window system makes no GLX context')
    assert 'survived' in completed.stdout


#: Look for adapters each way the engine does, with an EGL context current; what the context draws is read back afterwards.
KEEPING = """
import wgpu
from OpenGL import EGL
from OpenGL import GL
from OpenGLContext.renderapi.webgpu import glbackend, presentable
from OpenGLContext.testing.glcontext import hidden_window

def current():
    return EGL.eglQueryAPI(), EGL.eglGetCurrentDisplay(), EGL.eglGetCurrentContext(), EGL.eglGetCurrentSurface(EGL.EGL_DRAW)

with hidden_window():
    before = current()
    assert before[2], 'an offscreen window has an EGL context'
    if {how!r} == 'enumerated':
        glbackend.enumerate_adapters(wgpu)
    else:
        presentable.request_for(None, 'OpenGL', False, 'low-power')
    assert current() == before, (before, current())
    GL.glClearColor(0.0, 1.0, 0.0, 1.0)
    GL.glClear(GL.GL_COLOR_BUFFER_BIT)
    assert bytes(GL.glReadPixels(0, 0, 1, 1, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE)) == bytes((0, 255, 0, 255))
print('kept')
"""


@pytest.mark.skipif(sys.platform != 'linux', reason='EGL contexts are the offscreen windows of Linux')
@pytest.mark.parametrize('how', ['enumerated', 'requested for a window'])
def test_a_search_for_adapters_leaves_an_egl_context_current(how):
    environ = dict(os.environ, PYOPENGL_PLATFORM='egl', OPENGLCONTEXT_TEST_WINDOWING='offscreen')
    child = KEEPING.format(how=how)
    completed = subprocess.run([sys.executable, '-c', child], env=environ, capture_output=True, text=True, check=False, timeout=120)
    assert completed.returncode == 0, completed.stderr[-4000:]
    assert 'kept' in completed.stdout
