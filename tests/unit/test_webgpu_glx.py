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


def test_the_process_survives_and_keeps_its_context():
    completed = subprocess.run([sys.executable, '-c', CHILD], capture_output=True, text=True, check=False, timeout=120)
    assert completed.returncode == 0, completed.stderr[-4000:]
    if 'no GLX context here' in completed.stdout:
        pytest.skip('this window system makes no GLX context')
    assert 'survived' in completed.stdout
