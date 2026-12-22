"""The ``vulkan-wx`` window system: a wx window's handles from GDK, and frames presented to its swapchain.

GDK is replaced by a stand-in that answers as the library does, one case per kind of display.  The window is tried
under a virtual X server of its own (``xvfb-run``), never on the display of the session running the tests.
"""
import os
import shutil
import subprocess
import sys

import pytest

pytest.importorskip('wx')
pytest.importorskip('OpenGL.vk')

from OpenGLContext.backends.vulkan.shaders import translator_found  # noqa: E402 after the skips
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skips
from OpenGLContext.windowsystem import gdkinfo  # noqa: E402 after the skips


class Call:
    """A library function: a callable that takes ctypes' ``argtypes`` and ``restype`` as a real one does."""

    argtypes = restype = None

    def __init__(self, function):
        self.function = function

    def __call__(self, *arguments):
        return self.function(*arguments)


class FakeGDK:
    """The GDK and GObject calls ``display_info`` makes, for a display of one type."""

    def __init__(self, type_name, display=0xD15, connection=0xC0DE, default=True):
        self.type_name = type_name
        self.gdk_display_get_default = Call(lambda: display if default else None)
        self.g_type_name_from_instance = Call(lambda instance: type_name)
        self.gdk_x11_display_get_xdisplay = Call(lambda instance: connection)
        self.gdk_wayland_display_get_wl_display = Call(lambda instance: connection)


def test_an_x11_display_answers_its_display_pointer():
    fake = FakeGDK(b'GdkX11Display')
    assert gdkinfo.display_info(fake, fake) == ('x11', 0xC0DE)


def test_a_wayland_display_answers_its_wl_display():
    fake = FakeGDK(b'GdkWaylandDisplay')
    assert gdkinfo.display_info(fake, fake) == ('wayland', 0xC0DE)


def test_a_display_of_another_kind_is_named():
    fake = FakeGDK(b'GdkBroadwayDisplay')
    with pytest.raises(RuntimeError, match='GdkBroadwayDisplay'):
        gdkinfo.display_info(fake, fake)


def test_no_default_display_is_an_error():
    fake = FakeGDK(b'GdkX11Display', default=False)
    with pytest.raises(RuntimeError, match='no default display'):
        gdkinfo.display_info(fake, fake)


@pytest.mark.skipif(sys.platform in ('win32', 'darwin'), reason='the handles of a GTK window')
def test_a_window_handle_is_given_the_display_it_is_on():
    fake = FakeGDK(b'GdkWaylandDisplay')
    assert gdkinfo.window_info(0x1234, fake, fake) == {'platform': 'wayland', 'window': 0x1234, 'display': 0xC0DE}


def test_a_window_with_no_native_window_is_an_error():
    with pytest.raises(RuntimeError, match='no native window'):
        gdkinfo.window_info(0)


IN_A_WINDOW = """
import time
import wx
application = wx.App()
from OpenGLContext.context import Context
from OpenGLContext.scenegraph.basenodes import Appearance, Box, Material, Shape, Viewpoint, sceneGraph
context = Context(api='vulkan', windowsystem='wx', size=(160, 120))
system = context.windowsystem
assert system.name == 'vulkan-wx', system.name
context.sg = sceneGraph(children=[
    Viewpoint(position=(0.0, 0.0, 5.0)),
    Shape(geometry=Box(), appearance=Appearance(material=Material(diffuseColor=(1.0, 0.0, 0.0))))])

def draw(count):
    for _ in range(count):
        application.Yield(True)
        context.OnDraw(force=1)
        system.swap()

draw(5)
frame = system.readFrame()
red, green, blue = frame[frame.shape[0] // 2, frame.shape[1] // 2]
assert red > 100 and green < 50, (red, green, blue)
assert system.presenter.presented >= 1, system.presenter.presented
assert system.presentInfo()['platform'] == 'x11', system.presentInfo()
for size in [(220, 150), (120, 90), (300, 200)]:
    system.frame.SetClientSize(size)
    for _ in range(100):
        draw(1)
        client = system.window.GetClientSize()
        if (client.width, client.height) == size and system.size == size and system.presenter.size == size:
            break
        time.sleep(0.02)
    client = system.window.GetClientSize()
    assert (client.width, client.height) == size, (client, size)
    assert system.size == size and system.presenter.size == size, (system.size, system.presenter.size, size)
    frame = system.readFrame()
    assert frame.shape[:2] == (size[1], size[0]), (frame.shape, size)
messages = system.device.messages
assert not messages, messages[:3]
print('presented', flush=True)
system.release()
"""


def test_a_context_draws_into_a_wx_window_and_follows_its_size():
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
                       OPENGLCONTEXT_HIDDEN='0', GDK_BACKEND='x11')
    done = subprocess.run(['xvfb-run', '-a', sys.executable, '-c', IN_A_WINDOW], capture_output=True, text=True,
                          timeout=300, env=environment, check=False)
    assert done.stdout.strip().endswith('presented'), done.stderr[-3000:]
    assert done.returncode == 0, done.stderr[-3000:]
