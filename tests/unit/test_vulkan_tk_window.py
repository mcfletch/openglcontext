"""The ``vulkan-tk`` window system: frames presented to a Tk widget's swapchain.

The window is tried under a virtual X server of its own (``xvfb-run``), never on the display of the session running
the tests.
"""
import os
import shutil
import subprocess
import sys

import pytest

pytest.importorskip('tkinter')
pytest.importorskip('OpenGL.vk')
pytest.importorskip('OpenGL.Tk.vulkan', reason='the PyOpenGL here has no Vulkan Tk widget')

from OpenGLContext.backends.vulkan.shaders import translator_found  # noqa: E402 after the skips
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skips

IN_A_WINDOW = """
import time
from OpenGLContext.context import Context
from OpenGLContext.scenegraph.basenodes import Appearance, Box, Material, Shape, Viewpoint, sceneGraph
context = Context(api='vulkan', windowsystem='tk', size=(160, 120))
system = context.windowsystem
assert system.name == 'vulkan-tk', system.name
context.sg = sceneGraph(children=[
    Viewpoint(position=(0.0, 0.0, 5.0)),
    Shape(geometry=Box(), appearance=Appearance(material=Material(diffuseColor=(1.0, 0.0, 0.0))))])

def draw(count):
    for _ in range(count):
        system.window.update()
        context.OnDraw(force=1)
        system.swap()

draw(5)
frame = system.readFrame()
red, green, blue = frame[frame.shape[0] // 2, frame.shape[1] // 2]
assert red > 100 and green < 50, (red, green, blue)
assert system.presenter.presented >= 1, system.presenter.presented
assert system.presentInfo()['platform'] == 'x11', system.presentInfo()
for size in [(220, 150), (120, 90), (300, 200)]:
    system.root.geometry('%dx%d' % size)
    for _ in range(100):
        draw(1)
        if (system.window.winfo_width(), system.window.winfo_height()) == size and system.size == size == system.presenter.size:
            break
        time.sleep(0.02)
    assert (system.window.winfo_width(), system.window.winfo_height()) == size, size
    assert system.size == size and system.presenter.size == size, (system.size, system.presenter.size, size)
    assert system.readFrame().shape[:2] == (size[1], size[0])
messages = system.device.messages
assert not messages, messages[:3]
print('presented', flush=True)
system.release()
"""


def test_a_context_draws_into_a_tk_widget_and_follows_its_size():
    if not translator_found():
        pytest.skip('no WGSL to SPIR-V translator (naga)')
    if not shutil.which('xvfb-run'):
        pytest.skip('no xvfb-run, and the window is not tried on the display of this session')
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    environment = {name: value for name, value in os.environ.items()
                   if name not in ('DISPLAY', 'WAYLAND_DISPLAY', 'OPENGLCONTEXT_BACKEND')}
    environment.update(OPENGLCONTEXT_VULKAN_ADAPTER='software', OPENGLCONTEXT_VULKAN_VALIDATION='1',
                       OPENGLCONTEXT_HIDDEN='0')
    done = subprocess.run(['xvfb-run', '-a', sys.executable, '-c', IN_A_WINDOW], capture_output=True, text=True,
                          timeout=300, env=environment, check=False)
    assert done.stdout.strip().endswith('presented'), done.stderr[-3000:]
    assert done.returncode == 0, done.stderr[-3000:]
