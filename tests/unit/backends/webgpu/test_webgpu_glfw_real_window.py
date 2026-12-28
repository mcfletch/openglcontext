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
tests/unit/backends/webgpu/test_webgpu_glfw_real_window.py``.  The software adapter keeps a GPU out of it.
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

from OpenGLContext.testing.glcontext import webgpu_unavailable
from OpenGLContext.testing.paths import tests_root
from tests.helpers.webgpu_window import StubContext

GATE = 'OPENGLCONTEXT_REAL_WINDOW'


def require_display():
    """Skip the test unless a real window can be opened; the GLFW module where it can."""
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
    return glfw


@pytest.fixture
def real_window(monkeypatch):
    """The window system, open on a real window; the window and device are released afterwards."""
    glfw = require_display()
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
    from OpenGLContext.backends.webgpu.surface import WgpuSurface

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


#: What a child process runs: open the window system with the adapter in ``argv[1]`` and present three frames.
#: It prints what happened and exits 0 for a window or for a ``DeviceUnavailable``; any other end is a failure.
_OPEN_CHILD = """
import sys
import glfw
from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.render.device import DeviceUnavailable
from OpenGLContext.windowsystem import webgpuwindow
from tests.unit.backends.webgpu.test_webgpu_window import StubContext

context = StubContext()
system = webgpuwindow.WebGPUGLFWWindowSystem(context)
context.system = system
try:
    system.open(ContextDefinition(api='webgpu', size=(64, 48), windowsystem='webgpu-glfw', webgpuAdapter=sys.argv[1]))
except DeviceUnavailable as err:
    print('unavailable:', err)
    sys.exit(0)
try:
    for _frame in range(3):
        glfw.poll_events()
        system.swap()
    print('presented:', system.presenter.presented)
finally:
    system.release()
"""


@pytest.mark.parametrize('adapter', ['software', 'hardware', 'vulkan', 'opengl'])
def test_an_adapter_opens_a_window_or_is_refused_and_never_aborts_the_process(adapter, monkeypatch):
    """wgpu panics, and the process aborts, when a surface is configured for an adapter that cannot present to it.

    A child process opens the window, so an abort is a return code of -6 here and not the end of pytest.
    """
    require_display()
    root = tests_root(__file__).parent
    environment = dict(os.environ, OPENGLCONTEXT_HIDDEN='0', PYTHONPATH=os.pathsep.join([str(root), os.environ.get('PYTHONPATH', '')]))
    environment.pop('OPENGLCONTEXT_WEBGPU_ADAPTER', None)
    child = subprocess.run([sys.executable, '-c', _OPEN_CHILD, adapter], cwd=root, env=environment,
                           capture_output=True, text=True, timeout=120, check=False)
    assert child.returncode == 0, child.stderr[-2000:]
    assert child.stdout.startswith(('presented:', 'unavailable:')), child.stdout
    if child.stdout.startswith('unavailable:'):
        assert adapter in child.stdout.lower() and 'webgpu-glfw' in child.stdout, child.stdout


#: What a child process runs: ``argv[1]`` cycles of a window system that opens, runs its main loop and ends it, which terminates
#: GLFW, and opens again.  The frame outlasts the compositor's ping of a newly mapped window and then presents three
#: times with no event dispatch in between, so Mesa's Vulkan layer reads the ping off the display connection and queues it.
_CYCLES_CHILD = """
import sys
import threading
import time
import glfw
from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.windowsystem import webgpuwindow
from tests.unit.backends.webgpu.test_webgpu_window import LoopContext

for cycle in range(int(sys.argv[1])):
    context = LoopContext()
    system = webgpuwindow.WebGPUGLFWWindowSystem(context)
    context.system = system
    system.open(ContextDefinition(api='webgpu', size=(64, 48), windowsystem='webgpu-glfw', webgpuAdapter='software'))
    system.mainLoop()
    print('cycle', cycle, 'drawn', context.drawn, flush=True)
"""


def test_the_main_loop_ending_terminates_glfw_after_frames_were_presented_through_mesa(monkeypatch):
    """``glfw.terminate()`` segfaults in ``wl_display_disconnect`` when a Wayland event is queued for libdecor's ``xdg_wm_base``.

    libdecor is unloaded by ``glfw.terminate()``, and the queued ``ping`` names a message table inside it.  A child process
    runs the cycles, so a fault is a return code of -11 here and not the end of pytest.
    """
    require_display()
    cycles = 4
    root = tests_root(__file__).parent
    environment = dict(os.environ, OPENGLCONTEXT_HIDDEN='0', PYTHONPATH=os.pathsep.join([str(root), os.environ.get('PYTHONPATH', '')]))
    environment.pop('OPENGLCONTEXT_WEBGPU_ADAPTER', None)
    child = subprocess.run([sys.executable, '-c', _CYCLES_CHILD, str(cycles)], cwd=root, env=environment,
                           capture_output=True, text=True, timeout=240, check=False)
    assert child.returncode == 0, child.stderr[-2000:]
    assert child.stdout.count('cycle') == cycles, child.stdout
