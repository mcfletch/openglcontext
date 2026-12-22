"""The ``vulkan-pygame`` window system: SDL's window handles through ctypes, and frames presented to an SDL window.

The handles are read from a stand-in for SDL 2 that fills ``SDL_SysWMinfo`` as the library does, one case per
subsystem.  The window is tried under a virtual X server of its own (``xvfb-run``), never on the display of the
session running the tests.
"""
import ctypes
import os
import shutil
import subprocess
import sys

import pytest

pytest.importorskip('pygame')
pytest.importorskip('OpenGL.vk')

from OpenGLContext.backends.vulkan.shaders import translator_found  # noqa: E402 after the skips
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skips
from OpenGLContext.windowsystem import sdlinfo  # noqa: E402 after the skips


class Call:
    """A library function: a callable that takes ctypes' ``argtypes`` and ``restype`` as a real one does."""

    argtypes = restype = None

    def __init__(self, function):
        self.function = function

    def __call__(self, *arguments):
        return self.function(*arguments)


class FakeSDL:
    """The three SDL 2 calls ``window_info`` makes, filling ``SDL_SysWMinfo`` for one subsystem."""

    def __init__(self, subsystem, fill, windows=(1,)):
        self.subsystem, self.fill, self.windows = subsystem, fill, windows
        self.SDL_GetWindowFromID = Call(lambda identifier: 0xABC if identifier in self.windows else None)
        self.SDL_GetVersion = Call(self.version)
        self.SDL_GetWindowWMInfo = Call(self.info)

    @staticmethod
    def version(reference):
        version = reference._obj
        version.major, version.minor, version.patch = 2, 32, 10

    def info(self, window, reference):
        info = reference._obj
        info.subsystem = self.subsystem
        self.fill(info.info)
        return 1


def wayland(union):
    union.wl.display, union.wl.surface = 0x1000, 0x2000


def x11(union):
    union.x11.display, union.x11.window = 0x3000, 77


def windows(union):
    union.win.window = 0x4000


def test_a_wayland_window_is_its_surface_and_display():
    info = sdlinfo.window_info(FakeSDL(6, wayland), 1)
    assert info == {'platform': 'wayland', 'window': 0x2000, 'display': 0x1000}


def test_an_x11_window_is_its_window_and_display():
    info = sdlinfo.window_info(FakeSDL(2, x11), 1)
    assert info == {'platform': 'x11', 'window': 77, 'display': 0x3000}


def test_a_windows_window_is_its_hwnd_and_has_no_display():
    assert sdlinfo.window_info(FakeSDL(1, windows), 1) == {'platform': 'windows', 'window': 0x4000}


def test_a_subsystem_with_no_vulkan_surface_is_named():
    with pytest.raises(RuntimeError, match='subsystem 4'):
        sdlinfo.window_info(FakeSDL(4, lambda union: None), 1)


def test_a_window_id_sdl_does_not_know_is_an_error():
    with pytest.raises(RuntimeError, match='no window with the id 9'):
        sdlinfo.window_info(FakeSDL(6, wayland), 9)


def test_the_structure_has_sdls_layout():
    """The union starts after the 3-byte version and the int subsystem, pointer aligned; 64 bytes hold every member."""
    assert sdlinfo.SysWMInfo.info.offset == 8
    assert ctypes.sizeof(sdlinfo.SysWMInfo) == 8 + 64


def test_the_library_is_found_beside_pygame_or_on_the_system():
    try:
        library = sdlinfo.sdl_library()
    except OSError as error:
        pytest.skip(str(error))
    assert hasattr(library, 'SDL_GetWindowWMInfo')


IN_A_WINDOW = """
from OpenGLContext.context import Context
from OpenGLContext.scenegraph.basenodes import Appearance, Box, Material, Shape, Viewpoint, sceneGraph
context = Context(api='vulkan', windowsystem='pygame', size=(64, 48))
system = context.windowsystem
assert system.name == 'vulkan-pygame', system.name
context.sg = sceneGraph(children=[
    Viewpoint(position=(0.0, 0.0, 5.0)),
    Shape(geometry=Box(), appearance=Appearance(material=Material(diffuseColor=(1.0, 0.0, 0.0))))])
for _ in range(5):
    context.OnDraw(force=1)
    system.swap()
red, green, blue = system.readFrame()[24, 32]
assert red > 100 and green < 50, (red, green, blue)
assert system.presenter.presented >= 5, system.presenter.presented
assert system.presentInfo()['platform'] == 'x11', system.presentInfo()
messages = system.device.messages
assert not messages, messages[:3]
print('presented', flush=True)
context.OnQuit()
"""


def test_a_context_draws_into_an_sdl_window():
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
                       OPENGLCONTEXT_HIDDEN='0', SDL_VIDEODRIVER='x11')
    done = subprocess.run(['xvfb-run', '-a', sys.executable, '-c', IN_A_WINDOW], capture_output=True, text=True,
                          timeout=300, env=environment, check=False)
    assert done.stdout.strip().endswith('presented'), done.stderr[-3000:]
    assert done.returncode == 0, done.stderr[-3000:]
