"""A context on the WebGPU window system: no window, no GL context, a frame read back."""

import numpy as np
import pytest

from OpenGLContext import windowsystem
from OpenGLContext.context import Context
from OpenGLContext.render.device import BufferUsage, DeviceClosed, TextureFormat
from OpenGLContext.testing.glcontext import webgpu_unavailable


@pytest.fixture(autouse=True)
def a_webgpu_device_is_available():
    reason = webgpu_unavailable()
    if reason:
        pytest.skip(reason)


@pytest.fixture
def context():
    made = Context(api='webgpu', windowsystem='webgpu', size=(32, 24))
    yield made
    made.releaseWindow()


def test_the_window_system_is_registered():
    assert 'webgpu' in windowsystem.registered()
    assert windowsystem.load('webgpu').name == 'webgpu'


def test_a_webgpu_definition_opens_it(context):
    assert context.windowsystem.name == 'webgpu'
    assert context.contextDefinition.api == 'webgpu'


def test_the_definition_names_no_adapter_by_default(context):
    assert context.contextDefinition.webgpuAdapter == ''


def test_the_definition_chooses_the_adapter_by_kind_and_backend(monkeypatch):
    monkeypatch.delenv('OPENGLCONTEXT_WEBGPU_ADAPTER', raising=False)
    reason = webgpu_unavailable('software:vulkan')
    if reason:
        pytest.skip(reason)
    made = Context(api='webgpu', windowsystem='webgpu', size=(16, 16), webgpuAdapter='software:vulkan')
    try:
        device = made.windowsystem.device
        assert device.software
        assert device.description.endswith('CPU, Vulkan)')
    finally:
        made.releaseWindow()


def test_it_draws_with_no_gl(context):
    assert context.windowsystem.drawsWithGL is False
    assert context.windowsystem.makeCurrent() is None


def test_the_drawable_is_the_definitions_size(context):
    assert context.windowsystem.drawableSize() == (32, 24)
    assert context.viewportDimensions == (32, 24)


def test_a_frame_is_drawn_and_read_back_top_row_first(context):
    context.OnDraw(force=1)
    picture = context.windowsystem.readFrame()
    assert picture.shape == (24, 32, 3)
    assert picture.dtype == np.uint8


def test_no_gl_context_is_current_while_it_draws(context):
    from OpenGL import platform

    context.OnDraw(force=1)
    assert not platform.PLATFORM.GetCurrentContext()


def test_a_resize_makes_targets_of_the_new_size(context):
    context.OnResize(48, 16)
    assert context.windowsystem.drawableSize() == (48, 16)
    context.OnDraw(force=1)
    assert context.windowsystem.readFrame().shape == (16, 48, 3)


def test_the_window_system_owns_a_device_and_targets(context):
    system = context.windowsystem
    assert system.device.api == 'webgpu'
    assert (system.color.width, system.color.height) == (32, 24)
    assert system.depth.format == TextureFormat.DEPTH24


def test_releasing_closes_the_device(context):
    device = context.windowsystem.device
    context.releaseWindow()
    assert not context.windowsystem.isOpen()
    with pytest.raises(DeviceClosed):
        device.create_buffer(BufferUsage.VERTEX, data=np.zeros(4, np.float32))


def test_releasing_twice_is_releasing_once(context):
    context.releaseWindow()
    context.releaseWindow()
    assert not context.windowsystem.isOpen()


def test_the_main_loop_draws_the_requested_frames_and_lets_go():
    drawn = []

    class Counting(Context):
        frameCount = 3

        def OnDraw(self, force=1, *arguments):
            drawn.append(1)
            return super().OnDraw(force, *arguments)

    counting = Counting(api='webgpu', windowsystem='webgpu', size=(16, 16))
    counting.windowsystem.mainLoop()
    assert len(drawn) == 3
    assert not counting.windowsystem.isOpen()


def test_the_main_loop_ends_the_threads_claim_on_webgpu():
    from OpenGLContext.render import backend

    class Counting(Context):
        frameCount = 1

    counting = Counting(api='webgpu', windowsystem='webgpu', size=(16, 16))
    counting.windowsystem.mainLoop()
    assert backend.current().api != 'webgpu'
