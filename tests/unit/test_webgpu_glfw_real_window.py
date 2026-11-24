"""The ``webgpu-glfw`` window system on a real GLFW window and wgpu's native surface for it.

``test_webgpu_window.py`` and ``test_webgpu_present.py`` run the window system against a stand-in for GLFW
and a surface made of a texture.  This module runs the part those cannot: GLFW makes a window with no client
API, ``present_info`` reads its native handles, wgpu makes a surface from them, and the swap presents a
frame to it.

It is skipped unless ``OPENGLCONTEXT_REAL_WINDOW=1``, because it needs what a headless run lacks:

- a display server the process can reach (``WAYLAND_DISPLAY`` or ``DISPLAY``; the suite's offscreen runs
  unset both), and a GLFW build for its platform;
- a Vulkan driver with window-system integration, for wgpu to present through (lavapipe has it on Wayland and X11);
- a window that is mapped: a surface for an unmapped window presents nothing, so the test sets
  ``OPENGLCONTEXT_HIDDEN=0``.  The window is 64 by 48 pixels and is destroyed when the test ends.

Run it with ``OPENGLCONTEXT_REAL_WINDOW=1 OPENGLCONTEXT_WEBGPU_ADAPTER=software pytest -p no:cacheprovider
tests/unit/test_webgpu_glfw_real_window.py``.  The software adapter keeps a GPU out of it.
"""
import os

import pytest

from OpenGLContext.testing.glcontext import webgpu_unavailable
from tests.unit.test_webgpu_window import StubContext

GATE = 'OPENGLCONTEXT_REAL_WINDOW'


@pytest.fixture
def real_window(monkeypatch):
    """The window system, open on a real window; the window and device are released afterwards."""
    if os.environ.get(GATE) != '1':
        pytest.skip('opening a real window is asked for with %s=1: it needs a display server, GLFW, and a Vulkan '
                    'driver that can present to it' % (GATE,))
    if not (os.environ.get('WAYLAND_DISPLAY') or os.environ.get('DISPLAY')):
        pytest.skip('no display server: neither WAYLAND_DISPLAY nor DISPLAY is set')
    reason = webgpu_unavailable('software')
    if reason:
        pytest.skip(reason)
    glfw = pytest.importorskip('glfw')
    if not glfw.init():
        pytest.skip('glfw.init() failed: no display or no GLFW platform')
    glfw.terminate()
    monkeypatch.setenv('OPENGLCONTEXT_HIDDEN', '0')
    from OpenGLContext.contextdefinition import ContextDefinition
    from OpenGLContext.windowsystem import webgpuwindow

    context = StubContext()
    system = webgpuwindow.WebGPUGLFWWindowSystem(context)
    context.system = system
    system.open(ContextDefinition(api='webgpu', size=(64, 48), windowsystem='webgpu-glfw', webgpuAdapter='software'))
    try:
        yield system, glfw
    finally:
        system.release()


def test_the_surface_of_the_window_offers_a_format_and_a_present_mode(real_window):
    from OpenGLContext.renderapi.webgpu.surface import WgpuSurface

    system, _glfw = real_window
    presenter = system.presenter
    assert isinstance(presenter.surface, WgpuSurface)
    capabilities = presenter.surface.capabilities()
    assert presenter.format in capabilities.formats
    assert presenter.mode in capabilities.present_modes


def test_a_frame_swapped_is_presented_to_the_window(real_window):
    system, glfw = real_window
    device = system.device
    frame = device.begin_frame()
    with frame.render_pass(system.color, system.depth, clear=(0.2, 0.4, 0.6, 1.0)):
        pass
    device.submit(frame)
    for _frame in range(3):
        glfw.poll_events()
        system.swap()
    assert system.presenter.presented >= 1
    assert system.readFrame()[10, 10].tolist() == pytest.approx([51, 102, 153], abs=1)


def test_the_window_is_destroyed_with_the_system(real_window):
    system, _glfw = real_window
    system.release()
    assert not system.isOpen()
