"""A WebGPU device made while a GLX context is current (GL, WebGPU).

In a child process: wgpu's OpenGL backend aborts the process it fails in.
"""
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
        if not glbackend.glx_is_current():
            print('no GLX context here')
        elif {how!r} == 'enumerated':
            adapters = glbackend.enumerate_adapters(wgpu)
        else:
            adapters = [presentable.request_for(None, 'OpenGL', False, 'low-power')]
            print(adapters[0].info['backend_type'] if adapters[0] else 'no OpenGL adapter here')
        adapters = None
        gc.collect()
        assert glbackend.glx_is_current() or not glbackend._glx()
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
