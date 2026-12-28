"""Presenting Vulkan frames: a swapchain behind the engine's surface interface.

The swapchain is made on a headless surface (``VK_EXT_headless_surface``,
which lavapipe has), so no display is used.  The GLFW window is tried under a
virtual X server of its own (``xvfb-run``), never on the display of the session
running the tests.
"""
import os
import shutil
import subprocess
import sys

import numpy as np
import pytest

vk = pytest.importorskip('OpenGL.vk')

from OpenGLContext.backends.vulkan.adapters import served_platforms  # noqa: E402 after the skip
from OpenGLContext.backends.vulkan.device import VulkanDevice  # noqa: E402 after the skip
from OpenGLContext.backends.vulkan.surface import VulkanSurface  # noqa: E402 after the skip
from OpenGLContext.backends.vulkan.shaders import translator_found  # noqa: E402 after the skip
from OpenGLContext.render.device import DeviceUnavailable, SurfaceLost, TextureFormat, TextureUsage  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.windowsystem import webgpupresent  # noqa: E402 after the skip


@pytest.fixture(scope='module')
def shared():
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    device = VulkanDevice.create('software', validation=True, surface=True)
    if 'headless' not in device.surface_platforms:
        device.close()
        pytest.skip('no VK_EXT_headless_surface')
    yield device
    device.close()
    assert not device.messages


@pytest.fixture
def device(shared):
    before = len(shared.messages)
    yield shared
    assert not shared.messages[before:], 'the validation layer reported errors'


@pytest.fixture
def surface(device):
    made = VulkanSurface(device, {'platform': 'headless'})
    yield made
    made.close()


def test_a_surface_offers_formats_and_fifo(surface):
    found = surface.capabilities()
    assert 'fifo' in found.present_modes
    assert found.formats


def test_a_frame_drawn_into_the_surface_is_what_it_holds(device, surface):
    form = webgpupresent.choose_format(surface.capabilities().formats)
    surface.configure(form, (32, 16), 'fifo')
    for colour in ((1.0, 0.0, 0.0, 1.0), (0.0, 1.0, 0.0, 1.0), (0.0, 0.0, 1.0, 1.0), (1.0, 1.0, 0.0, 1.0)):
        target = surface.acquire()
        assert (target.width, target.height) == (32, 16)
        frame = device.begin_frame()
        with frame.render_pass(target, None, clear=colour):
            pass
        device.submit(frame)
        found = device.read_texture(target)[8, 16].astype(float) / 255.0
        if form in (TextureFormat.BGRA8_UNORM, TextureFormat.BGRA8_SRGB):
            found = found[[2, 1, 0, 3]]
        assert np.allclose(found, colour, atol=0.01)
        surface.present()


def test_a_surface_configured_again_at_another_size(device, surface):
    form = webgpupresent.choose_format(surface.capabilities().formats)
    for size in ((32, 16), (48, 40), (8, 8)):
        surface.configure(form, size, 'fifo')
        target = surface.acquire()
        assert (target.width, target.height) == size
        frame = device.begin_frame()
        with frame.render_pass(target, None):
            pass
        device.submit(frame)
        surface.present()


def test_a_surface_configured_again_waits_for_the_queue_before_it_destroys_what_a_present_waited_on(device, surface, monkeypatch):
    """A present waits on a semaphore the device's fences do not report; only the queue being idle says it has been consumed."""
    from OpenGL import vk

    form = webgpupresent.choose_format(surface.capabilities().formats)
    surface.configure(form, (32, 16), 'fifo')
    for _ in range(3):
        target = surface.acquire()
        frame = device.begin_frame()
        with frame.render_pass(target, None, clear=(0.0, 0.0, 1.0, 1.0)):
            pass
        device.submit(frame)
        surface.present()
    order = []

    def noting(name):
        real = getattr(vk, name)
        return lambda *arguments: order.append(name) or real(*arguments)

    for name in ('vkQueueWaitIdle', 'vkDestroySemaphore', 'vkDestroySwapchainKHR'):
        monkeypatch.setattr(vk, name, noting(name))
    surface.configure(form, (48, 40), 'fifo')
    assert 'vkQueueWaitIdle' in order
    assert order.index('vkQueueWaitIdle') < min(order.index(name) for name in order if name.startswith('vkDestroy'))


def test_a_surface_not_configured_gives_no_texture(surface):
    with pytest.raises(SurfaceLost):
        surface.acquire()


def test_presenting_without_acquiring(device, surface):
    surface.configure(webgpupresent.choose_format(surface.capabilities().formats), (8, 8), 'fifo')
    with pytest.raises(ValueError, match='acquire'):
        surface.present()


def test_a_presenter_puts_frames_on_the_surface(device, surface):
    presenter = webgpupresent.Presenter(device, surface)
    presenter.configure((16, 16))
    source = device.create_texture(16, 16, TextureFormat.RGBA8_UNORM,
                                   TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC)
    for _ in range(8):
        frame = device.begin_frame()
        with frame.render_pass(source, None, clear=(0.0, 0.5, 1.0, 1.0)):
            pass
        device.submit(frame)
        assert presenter.present(source)
    assert presenter.presented == 8


def test_the_copy_into_the_surface_is_not_a_frame_in_flight(device, surface, monkeypatch):
    """A picture is the scene's submission; counting its copy too lets the host run only one picture ahead of the GPU."""
    presenter = webgpupresent.Presenter(device, surface)
    presenter.configure((16, 16))
    source = device.create_texture(16, 16, TextureFormat.RGBA8_UNORM,
                                   TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC)
    counted = []
    submit = device.timeline.submit

    def spy(commands, kept=None, frame=False, **keywords):
        counted.append((bool(commands), frame))
        return submit(commands, kept, frame=frame, **keywords)

    monkeypatch.setattr(device.timeline, 'submit', spy)
    pictures = 6
    for _ in range(pictures):
        frame = device.begin_frame()
        with frame.render_pass(source, None, clear=(0.0, 0.5, 1.0, 1.0)):
            pass
        device.submit(frame)
        assert presenter.present(source)
    assert sum(1 for _recorded, frame in counted if frame) == pictures
    assert device.timeline.frames_pending <= device.frames_in_flight


def test_a_surface_for_a_platform_there_is_none_for(device):
    with pytest.raises(DeviceUnavailable, match='amiga'):
        VulkanSurface(device, {'platform': 'amiga'})


def test_a_device_made_for_no_surface_makes_none():
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    made = VulkanDevice.create('software')
    try:
        with pytest.raises(DeviceUnavailable, match='surface=True'):
            VulkanSurface(made, {'platform': 'headless'})
    finally:
        made.close()


IN_A_WINDOW = """
import numpy as np
from OpenGLContext.context import Context
from OpenGLContext.scenegraph.basenodes import Appearance, Box, Material, Shape, Viewpoint, sceneGraph
context = Context(api='vulkan', windowsystem='glfw', size=(64, 48))
system = context.windowsystem
assert system.name == 'vulkan-glfw', system.name
context.sg = sceneGraph(children=[
    Viewpoint(position=(0.0, 0.0, 5.0)),
    Shape(geometry=Box(), appearance=Appearance(material=Material(diffuseColor=(1.0, 0.0, 0.0))))])
for _ in range(5):
    context.OnDraw(force=1)
    system.swap()
red, green, blue = system.readFrame()[24, 32]
assert red > 100 and green < 50, (red, green, blue)
assert system.presenter.presented >= 5, system.presenter.presented
context.OnResize(80, 60)
context.OnDraw(force=1)
system.swap()
messages = system.device.messages
context.releaseWindow()
assert not messages, messages[:3]
print('presented')
"""


def test_a_context_draws_into_a_glfw_window():
    if not translator_found():
        pytest.skip('no WGSL to SPIR-V translator (naga)')
    if not shutil.which('xvfb-run'):
        pytest.skip('no xvfb-run, and the window is not tried on the display of this session')
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    environment = {name: value for name, value in os.environ.items()
                   if name not in ('DISPLAY', 'WAYLAND_DISPLAY', 'OPENGLCONTEXT_BACKEND')}
    # GLFW takes its Wayland library from the session's type, and that library reaches the session's compositor without WAYLAND_DISPLAY.
    environment.update(OPENGLCONTEXT_VULKAN_ADAPTER='software', OPENGLCONTEXT_VULKAN_VALIDATION='1',
                       OPENGLCONTEXT_HIDDEN='0', XDG_SESSION_TYPE='x11', PYGLFW_LIBRARY_VARIANT='x11')
    done = subprocess.run(['xvfb-run', '-a', sys.executable, '-c', IN_A_WINDOW], capture_output=True, text=True,
                          timeout=300, env=environment)
    assert done.stdout.strip().endswith('presented'), done.stderr[-3000:]


@pytest.mark.parametrize('driver, served', [
    (vk.VK_DRIVER_ID_NVIDIA_PROPRIETARY, {'x11', 'wayland'}),
    (vk.VK_DRIVER_ID_MESA_LLVMPIPE, {'headless', 'x11', 'wayland'}),
])
def test_nvidias_driver_is_not_given_a_headless_surface(driver, served):
    """The loader lists VK_EXT_headless_surface where any driver has it, and NVIDIA's segfaults on the surface."""
    platforms = served_platforms(frozenset({'headless', 'x11', 'wayland'}), int(driver))
    assert platforms == served
