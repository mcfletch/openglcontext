"""The WebGPU window system that presents into a GLFW window, against a stand-in for GLFW and a surface made of a texture.

No window is made and no display is used: the GLFW module is replaced by an object that records what the window
system asks of it, and the surface by an offscreen texture.  What this holds is the window system's own
behaviour: the window it asks GLFW for, the sizes it draws at, the callbacks it binds, what its swap does.  The
route through a real GLFW window and wgpu's surface for it is ``test_webgpu_glfw_real_window.py``, which runs
where a display and a presenting Vulkan driver are asked for.
"""

import threading
import time

import numpy as np
import pytest

from OpenGLContext import windowsystem
from OpenGLContext.render.device import BufferUsage, DeviceClosed, DeviceUnavailable, TextureFormat
from OpenGLContext.testing.glcontext import webgpu_unavailable
from tests.unit.test_webgpu_present import FakeSurface


class FakeGLFW:
    """What the GLFW window systems ask of the glfw module, recorded."""

    CLIENT_API, NO_API, RESIZABLE, VISIBLE, DECORATED, TRUE, FALSE = 1, 2, 3, 4, 5, 1, 0
    PLATFORM_WAYLAND, PLATFORM_X11 = 1, 2

    def __init__(self):
        self.hints = []
        self.created = []
        self.callbacks = {}
        self.framebuffer = (32, 24)
        #: When set, the display's scale: a window's framebuffer is its size times it, and the primary monitor reports it.
        self.scale = None
        self.window_size = (0, 0)
        self.destroyed = []
        self.terminated = False
        self.closing = False
        #: The calls that end a window system's use of GLFW, in the order they were made.
        self.calls = []

    def init(self):
        return True

    def terminate(self):
        self.calls.append('terminate')
        self.terminated = True

    def default_window_hints(self):
        self.hints.clear()

    def window_hint(self, hint, value):
        self.hints.append((hint, value))

    def get_primary_monitor(self):
        return None if self.scale is None else 'the-monitor'

    def get_monitor_content_scale(self, monitor):
        return (self.scale, self.scale)

    def get_window_size(self, window):
        return self.window_size

    def set_window_size(self, window, width, height):
        self.window_size = (width, height)

    def create_window(self, width, height, title, monitor, share):
        self.created.append((width, height, title))
        self.window_size = (width, height)
        return 'the-window'

    def destroy_window(self, window):
        self.calls.append('destroy_window')
        self.destroyed.append(window)

    def get_framebuffer_size(self, window):
        if self.scale is None:
            return self.framebuffer
        return (round(self.window_size[0] * self.scale), round(self.window_size[1] * self.scale))

    def window_should_close(self, window):
        return self.closing

    def set_window_should_close(self, window, flag):
        self.closing = flag

    def poll_events(self):
        self.calls.append('poll_events')

    def get_platform(self):
        return self.PLATFORM_X11

    def get_win32_window(self, window):
        return 1

    def get_cocoa_window(self, window):
        return 1

    def get_x11_window(self, window):
        return 1

    def get_x11_display(self):
        return 2

    def destroy_cursor(self, cursor):
        pass

    def __getattr__(self, name):
        if name.startswith('set_') and name.endswith('_callback'):
            def record(window, function):
                self.callbacks[name] = function
            return record
        raise AttributeError(name)


class StubContext:
    def __init__(self):
        self.resized = []
        self.system = None

    loopTrace = None
    deferRedraw = False

    def getApplicationName(self):
        return 'a test'

    def closeJournals(self, reason):
        pass

    def OnResize(self, width, height):
        self.resized.append((width, height))
        self.system.resize(width, height)

    def OnQuit(self):
        self.system.quit()


class LoopContext(StubContext):
    """A context the main loop can run: its one frame presents, stalls, presents three more times, and ends the loop.

    ``test_webgpu_glfw_real_window.py`` runs it on a real window, where the stall outlasts the compositor's ping of a newly
    mapped window and the presents after it are the first reads of the display connection since the last event dispatch.
    """

    drawPollTimeout = 0.01

    def __init__(self):
        super().__init__()
        self.redrawRequest = threading.Event()
        self.drawn = 0

    def runRenderQueue(self):
        pass

    def pumpKeyRepeats(self):
        pass

    def OnIdle(self):
        pass

    def runFrameHooks(self):
        pass

    def OnDraw(self, force=0):
        self.drawn += 1
        self.system.swap()
        time.sleep(1.0)
        for _frame in range(3):
            self.system.swap()
        self.system.finished = True


@pytest.fixture
def opened(monkeypatch):
    reason = webgpu_unavailable()
    if reason:
        pytest.skip(reason)
    from OpenGLContext.contextdefinition import ContextDefinition
    from OpenGLContext.windowsystem import glfw as glfwsystem
    from OpenGLContext.windowsystem import webgpuwindow

    fake = FakeGLFW()
    surfaces = []

    def make_surface(device, info, canvas):
        made = FakeSurface(device, formats=(TextureFormat.BGRA8_UNORM,))
        made.info = info
        surfaces.append(made)
        return made

    monkeypatch.setattr(webgpuwindow, 'glfw', fake)
    monkeypatch.setattr(glfwsystem, 'glfw', fake)
    monkeypatch.setattr(webgpuwindow.WebGPUGLFWWindowSystem, 'canvasFactory', staticmethod(lambda info: None))
    monkeypatch.setattr(webgpuwindow.WebGPUGLFWWindowSystem, 'surfaceFactory', staticmethod(make_surface))
    context = StubContext()
    system = webgpuwindow.WebGPUGLFWWindowSystem(context)
    context.system = system
    definition = ContextDefinition(api='webgpu', size=(32, 24), windowsystem='webgpu-glfw', vsync=True)
    system.open(definition)
    yield system, fake, surfaces[0], context
    system.release()


def test_the_window_system_is_registered_and_a_webgpu_context_that_names_glfw_takes_it():
    from OpenGLContext.context import Context
    from OpenGLContext.contextdefinition import ContextDefinition
    from OpenGLContext.renderapi import contexts

    assert 'webgpu-glfw' in windowsystem.registered()
    definition = ContextDefinition(api='webgpu', windowsystem='glfw')
    contexts.settle(definition)
    assert Context.chooseWindowSystem(definition) == 'webgpu-glfw'
    contexts.require_window_system('webgpu', 'webgpu-glfw')
    with pytest.raises(windowsystem.WindowSystemUnavailable):
        contexts.require_window_system('gl', 'webgpu-glfw')


def test_a_webgpu_context_that_names_nothing_stays_offscreen(monkeypatch):
    from OpenGLContext.context import Context
    from OpenGLContext.contextdefinition import ContextDefinition

    monkeypatch.delenv('OPENGLCONTEXT_BACKEND', raising=False)
    from OpenGLContext.renderapi import contexts

    definition = ContextDefinition(api='webgpu')
    contexts.settle(definition)
    assert Context.chooseWindowSystem(definition) == 'webgpu'


def test_an_empty_request_for_a_gl_window_never_falls_back_to_it():
    assert windowsystem.choose(
        '', api='gl', registered=('webgpu-glfw', 'glfw'), probe=lambda name: None, systems=windowsystem.load,
    ) == 'glfw'


def test_the_window_is_asked_for_with_no_client_api_so_that_no_gl_context_is_made(opened):
    _system, fake, _surface, _context = opened
    assert (fake.CLIENT_API, fake.NO_API) in fake.hints
    assert (fake.RESIZABLE, fake.TRUE) in fake.hints
    assert fake.created == [(32, 24, 'a test')]


def test_a_hidden_run_asks_for_a_window_that_is_never_mapped(monkeypatch):
    from OpenGLContext import renderoptions
    from OpenGLContext.windowsystem import webgpuwindow

    fake = FakeGLFW()
    monkeypatch.setattr(webgpuwindow, 'glfw', fake)
    monkeypatch.setattr(renderoptions, 'hidden_window', lambda: True)
    assert (fake.VISIBLE, fake.FALSE) in webgpuwindow.window_hints()
    assert (fake.DECORATED, fake.FALSE) in webgpuwindow.window_hints()


def test_the_surface_is_made_from_the_native_handles_of_the_window(opened):
    _system, _fake, surface, _context = opened
    assert surface.info['platform'] in ('x11', 'wayland', 'windows', 'cocoa')


@pytest.mark.parametrize('platform, name', [('win32', 'windows'), ('darwin', 'cocoa'), ('linux', 'x11')])
def test_the_stand_in_for_glfw_answers_the_native_handles_of_every_platform(platform, name):
    """The window system asks GLFW for the handles of the platform the tests run on."""
    from OpenGLContext.windowsystem.webgpupresent import present_info

    assert present_info(FakeGLFW(), 'the-window', platform)['platform'] == name


def test_it_draws_with_no_gl_and_binds_no_context(opened):
    system, _fake, _surface, _context = opened
    assert system.drawsWithGL is False
    assert system.makeCurrent() is None
    assert system.sharedContext() is None


def test_the_drawable_is_the_windows_framebuffer_and_the_targets_are_that_size(opened):
    system, fake, _surface, _context = opened
    assert system.drawableSize() == (32, 24)
    assert (system.color.width, system.color.height) == (32, 24)
    assert (system.depth.width, system.depth.height) == (32, 24)
    assert system.window == 'the-window'


def test_a_display_that_scales_gives_a_framebuffer_larger_than_the_window(monkeypatch):
    reason = webgpu_unavailable()
    if reason:
        pytest.skip(reason)
    from OpenGLContext.contextdefinition import ContextDefinition
    from OpenGLContext.windowsystem import glfw as glfwsystem
    from OpenGLContext.windowsystem import webgpuwindow

    fake = FakeGLFW()
    fake.framebuffer = (64, 48)
    monkeypatch.setattr(webgpuwindow, 'glfw', fake)
    monkeypatch.setattr(glfwsystem, 'glfw', fake)
    monkeypatch.setattr(webgpuwindow.WebGPUGLFWWindowSystem, 'canvasFactory', staticmethod(lambda info: None))
    monkeypatch.setattr(webgpuwindow.WebGPUGLFWWindowSystem, 'surfaceFactory',
                        staticmethod(lambda device, info, canvas: FakeSurface(device)))
    context = StubContext()
    system = webgpuwindow.WebGPUGLFWWindowSystem(context)
    system.open(ContextDefinition(api='webgpu', size=(32, 24), vsync=True))
    try:
        assert fake.created[0][:2] == (32, 24)
        assert system.drawableSize() == (64, 48)
        assert (system.color.width, system.color.height) == (64, 48)
    finally:
        system.release()


@pytest.mark.parametrize('scale,window', [(2.0, (1920, 1080)), (1.0, (3840, 2160))])
def test_a_size_in_pixels_makes_a_window_whose_framebuffer_has_that_many(monkeypatch, scale, window):
    """A 3840x2160 picture is 3840x2160 pixels on a display scaled by 2 as on one that is not."""
    reason = webgpu_unavailable()
    if reason:
        pytest.skip(reason)
    from OpenGLContext.contextdefinition import ContextDefinition
    from OpenGLContext.windowsystem import glfw as glfwsystem
    from OpenGLContext.windowsystem import webgpuwindow

    fake = FakeGLFW()
    fake.scale = scale
    monkeypatch.setattr(webgpuwindow, 'glfw', fake)
    monkeypatch.setattr(glfwsystem, 'glfw', fake)
    monkeypatch.setattr(webgpuwindow.WebGPUGLFWWindowSystem, 'canvasFactory', staticmethod(lambda info: None))
    monkeypatch.setattr(webgpuwindow.WebGPUGLFWWindowSystem, 'surfaceFactory',
                        staticmethod(lambda device, info, canvas: FakeSurface(device)))
    system = webgpuwindow.WebGPUGLFWWindowSystem(StubContext())
    system.open(ContextDefinition(api='webgpu', size=(3840, 2160), sizeInPixels=True, vsync=True))
    try:
        assert fake.created[0][:2] == window
        assert fake.get_framebuffer_size('the-window') == (3840, 2160)
        assert system.drawableSize() == (3840, 2160)
    finally:
        system.release()


def test_a_size_in_toolkit_units_is_the_window_whatever_the_scale(monkeypatch):
    reason = webgpu_unavailable()
    if reason:
        pytest.skip(reason)
    from OpenGLContext.contextdefinition import ContextDefinition
    from OpenGLContext.windowsystem import glfw as glfwsystem
    from OpenGLContext.windowsystem import webgpuwindow

    fake = FakeGLFW()
    fake.scale = 2.0
    monkeypatch.setattr(webgpuwindow, 'glfw', fake)
    monkeypatch.setattr(glfwsystem, 'glfw', fake)
    monkeypatch.setattr(webgpuwindow.WebGPUGLFWWindowSystem, 'canvasFactory', staticmethod(lambda info: None))
    monkeypatch.setattr(webgpuwindow.WebGPUGLFWWindowSystem, 'surfaceFactory',
                        staticmethod(lambda device, info, canvas: FakeSurface(device)))
    system = webgpuwindow.WebGPUGLFWWindowSystem(StubContext())
    system.open(ContextDefinition(api='webgpu', size=(1920, 1080), vsync=True))
    try:
        assert fake.created[0][:2] == (1920, 1080)
        assert fake.get_framebuffer_size('the-window') == (3840, 2160)
    finally:
        system.release()


def test_a_surface_that_grants_less_than_the_framebuffer_is_drawn_at_what_it_was_granted(monkeypatch):
    """A frame larger than the swapchain would be copied texel for texel and cut off at its top left corner."""
    reason = webgpu_unavailable()
    if reason:
        pytest.skip(reason)
    from OpenGLContext.contextdefinition import ContextDefinition
    from OpenGLContext.windowsystem import glfw as glfwsystem
    from OpenGLContext.windowsystem import webgpuwindow

    fake = FakeGLFW()
    fake.framebuffer = (32, 24)
    monkeypatch.setattr(webgpuwindow, 'glfw', fake)
    monkeypatch.setattr(glfwsystem, 'glfw', fake)
    monkeypatch.setattr(webgpuwindow.WebGPUGLFWWindowSystem, 'canvasFactory', staticmethod(lambda info: None))
    monkeypatch.setattr(webgpuwindow.WebGPUGLFWWindowSystem, 'surfaceFactory',
                        staticmethod(lambda device, info, canvas: FakeSurface(device, grant=(24, 18))))
    context = StubContext()
    system = context.system = webgpuwindow.WebGPUGLFWWindowSystem(context)
    system.open(ContextDefinition(api='webgpu', size=(32, 24), vsync=True))
    try:
        assert system.drawableSize() == (24, 18)
        assert (system.color.width, system.color.height) == (24, 18)
        system.onFramebufferSize('the-window', 48, 36)
        assert system.drawableSize() == (24, 18)
        assert (system.color.width, system.color.height) == (24, 18)
        system.swap()
    finally:
        system.release()


def test_the_surface_is_configured_at_the_framebuffer_when_the_window_opens(opened):
    _system, _fake, surface, _context = opened
    assert surface.configurations == [(TextureFormat.BGRA8_UNORM, (32, 24), 'fifo')]


def test_the_swap_presents_the_frame_just_drawn(opened):
    system, _fake, surface, _context = opened
    device = system.device
    frame = device.begin_frame()
    with frame.render_pass(system.color, system.depth, clear=(0.2, 0.4, 0.6, 1.0)):
        pass
    device.submit(frame)
    system.swap()
    assert surface.presented == 1
    blue, green, red, _alpha = device.read_texture(surface.texture)[10, 10].tolist()
    assert (red, green, blue) == pytest.approx((51, 102, 153), abs=1)
    assert system.readFrame()[10, 10].tolist() == pytest.approx([51, 102, 153], abs=1)


def test_a_resize_of_the_framebuffer_reaches_the_context_and_remakes_the_targets_and_the_surface(opened):
    system, fake, surface, context = opened
    system.onFramebufferSize('the-window', 48, 36)
    assert context.resized == [(48, 36)]
    assert system.size == (48, 36)
    assert (system.color.width, system.color.height) == (48, 36)
    assert surface.configurations[-1] == (TextureFormat.BGRA8_UNORM, (48, 36), 'fifo')


def test_a_minimised_window_keeps_its_targets_and_presents_nothing(opened):
    system, _fake, surface, context = opened
    system.onFramebufferSize('the-window', 0, 0)
    assert context.resized == []
    assert system.size == (32, 24)
    system.swap()
    assert surface.presented == 0
    system.onFramebufferSize('the-window', 32, 24)
    system.swap()
    assert surface.presented == 1


def test_turning_vsync_off_changes_the_present_mode(opened):
    from OpenGLContext.contextdefinition import ContextDefinition

    system, _fake, surface, _context = opened
    assert system.applyVSync(ContextDefinition(api='webgpu', vsync=False))
    assert surface.configurations[-1][2] == 'immediate'
    assert not system.applyVSync(ContextDefinition(api='webgpu', vsync=False))
    assert system.applyVSync(ContextDefinition(api='webgpu', vsync=True))
    assert surface.configurations[-1][2] == 'fifo'


def test_the_input_callbacks_are_the_glfw_window_systems(opened):
    from OpenGLContext.windowsystem.glfw import GLFWWindowSystem

    system, fake, _surface, _context = opened
    system.bindCallbacks()
    assert set(fake.callbacks) >= {'set_key_callback', 'set_mouse_button_callback', 'set_cursor_pos_callback',
                                   'set_scroll_callback', 'set_framebuffer_size_callback', 'set_window_close_callback',
                                   'set_window_focus_callback', 'set_char_callback'}
    assert fake.callbacks['set_key_callback'] == system.onKey
    assert type(system).onKey is GLFWWindowSystem.onKey


def test_a_close_request_ends_the_loop(opened):
    system, fake, _surface, _context = opened
    assert system.running()
    fake.closing = True
    assert not system.running()


def test_releasing_destroys_the_window_and_closes_the_surface_and_the_device(opened):
    system, fake, surface, _context = opened
    device = system.device
    system.release()
    assert fake.destroyed == ['the-window']
    assert surface.closed
    assert not system.isOpen()
    with pytest.raises(DeviceClosed):
        device.create_buffer(BufferUsage.VERTEX, data=np.zeros(4, np.float32))
    system.release()
    assert fake.destroyed == ['the-window']


def test_a_window_that_cannot_be_made_gives_the_device_back(monkeypatch):
    reason = webgpu_unavailable()
    if reason:
        pytest.skip(reason)
    from OpenGLContext.contextdefinition import ContextDefinition
    from OpenGLContext.windowsystem import webgpuwindow

    fake = FakeGLFW()
    fake.create_window = lambda *args: None
    monkeypatch.setattr(webgpuwindow, 'glfw', fake)
    system = webgpuwindow.WebGPUGLFWWindowSystem(StubContext())
    with pytest.raises(RuntimeError, match='GLFW window'):
        system.open(ContextDefinition(api='webgpu'))
    assert fake.terminated
    assert not system.isOpen()


def test_a_surface_that_cannot_be_made_gives_the_window_and_the_device_back(monkeypatch):
    reason = webgpu_unavailable()
    if reason:
        pytest.skip(reason)
    from OpenGLContext.contextdefinition import ContextDefinition
    from OpenGLContext.windowsystem import glfw as glfwsystem
    from OpenGLContext.windowsystem import webgpuwindow

    def refuse(device, info, canvas):
        raise RuntimeError('no surface')

    fake = FakeGLFW()
    monkeypatch.setattr(webgpuwindow, 'glfw', fake)
    monkeypatch.setattr(glfwsystem, 'glfw', fake)
    monkeypatch.setattr(webgpuwindow.WebGPUGLFWWindowSystem, 'canvasFactory', staticmethod(lambda info: None))
    monkeypatch.setattr(webgpuwindow.WebGPUGLFWWindowSystem, 'surfaceFactory', staticmethod(refuse))
    system = webgpuwindow.WebGPUGLFWWindowSystem(StubContext())
    with pytest.raises(RuntimeError, match='no surface'):
        system.open(ContextDefinition(api='webgpu'))
    assert fake.destroyed == ['the-window']
    assert system.device is None


def test_a_lost_device_is_replaced_with_a_surface_and_a_presenter_for_the_new_one(opened):
    from tests.unit.test_webgpu_device_loss import lose

    system, _fake, surface, _context = opened
    lost = system.device
    lose(lost)
    device = system.liveDevice()
    assert device is not lost and device.lost is None
    assert surface.closed
    fresh = system.presenter.surface
    assert fresh is not surface and fresh.device is device
    assert fresh.configurations == [(TextureFormat.BGRA8_UNORM, (32, 24), 'fifo')]
    assert system.size == (32, 24)
    frame = device.begin_frame()
    with frame.render_pass(system.color, system.depth, clear=(0.2, 0.4, 0.6, 1.0)):
        pass
    device.submit(frame)
    system.swap()
    assert fresh.presented == 1


def test_a_swap_after_the_loss_presents_nothing_until_the_device_is_replaced(opened):
    from tests.unit.test_webgpu_device_loss import lose

    system, _fake, surface, _context = opened
    lose(system.device)
    system.swap()
    assert surface.presented == 0


def test_where_no_device_can_be_made_after_the_loss_the_window_is_given_back(opened, monkeypatch):
    from OpenGLContext.renderapi.webgpu.device import WebGPUDevice
    from tests.unit.test_webgpu_device_loss import lose

    system, fake, surface, _context = opened

    def refuse(prefer='', environ=None):
        raise DeviceUnavailable('no adapters left')

    monkeypatch.setattr(WebGPUDevice, 'create', staticmethod(refuse))
    lose(system.device)
    assert system.liveDevice() is None
    assert not system.isOpen()
    assert surface.closed
    assert fake.destroyed == ['the-window']


def refusing_window(monkeypatch, request):
    """A window system over the stand-in GLFW, with a canvas that wgpu is asked about through ``request``; the surfaces it makes are listed."""
    from OpenGLContext.renderapi.webgpu import presentable
    from OpenGLContext.windowsystem import glfw as glfwsystem
    from OpenGLContext.windowsystem import webgpuwindow

    fake = FakeGLFW()
    surfaces = []

    def make_surface(device, info, canvas):
        made = FakeSurface(device, formats=(TextureFormat.BGRA8_UNORM,))
        surfaces.append(made)
        return made

    monkeypatch.setattr(webgpuwindow, 'glfw', fake)
    monkeypatch.setattr(glfwsystem, 'glfw', fake)
    monkeypatch.setattr(presentable, 'request_for', request)
    monkeypatch.setattr(webgpuwindow.WebGPUGLFWWindowSystem, 'canvasFactory', staticmethod(lambda info: 'a canvas'))
    monkeypatch.setattr(webgpuwindow.WebGPUGLFWWindowSystem, 'surfaceFactory', staticmethod(make_surface))
    context = StubContext()
    system = webgpuwindow.WebGPUGLFWWindowSystem(context)
    context.system = system
    return system, fake, surfaces


def adapters_of_wgpu():
    import wgpu

    from OpenGLContext.renderapi.webgpu import glbackend

    return glbackend.enumerate_adapters(wgpu)


def test_an_adapter_that_cannot_present_to_the_window_is_refused_before_any_surface_is_configured(monkeypatch):
    from OpenGLContext.contextdefinition import ContextDefinition
    from OpenGLContext.renderapi.webgpu.presentable import NotPresentable

    reason = webgpu_unavailable('software')
    if reason:
        pytest.skip(reason)
    system, fake, surfaces = refusing_window(monkeypatch, lambda canvas, backend, fallback, power: None)
    with pytest.raises(NotPresentable, match='cannot present to a webgpu-glfw window') as raised:
        system.open(ContextDefinition(api='webgpu', size=(32, 24), webgpuAdapter='software', vsync=True))
    assert isinstance(raised.value, DeviceUnavailable)
    assert surfaces == []
    assert fake.destroyed == ['the-window']
    assert system.device is None and system.canvas is None and not system.isOpen()


def test_an_adapter_that_can_present_to_the_window_opens_it_and_is_asked_about_the_window_canvas(monkeypatch):
    from OpenGLContext.contextdefinition import ContextDefinition

    reason = webgpu_unavailable('software')
    if reason:
        pytest.skip(reason)
    asked = []
    enumerated = adapters_of_wgpu()

    def request(canvas, backend, fallback, power):
        asked.append(canvas)
        return next((a for a in enumerated if str(a.info['backend_type']) == backend
                     and (str(a.info['adapter_type']) == 'CPU') == fallback), None)

    system, _fake, surfaces = refusing_window(monkeypatch, request)
    system.open(ContextDefinition(api='webgpu', size=(32, 24), webgpuAdapter='software', vsync=True))
    try:
        assert asked and set(asked) == {'a canvas'}
        assert system.isOpen() and len(surfaces) == 1
        assert surfaces[0].configurations == [(TextureFormat.BGRA8_UNORM, (32, 24), 'fifo')]
    finally:
        system.release()


def test_a_replacement_device_is_refused_the_same_way_and_leaves_the_window_system_closed(monkeypatch):
    from OpenGLContext.contextdefinition import ContextDefinition
    from OpenGLContext.renderapi.webgpu import presentable
    from tests.unit.test_webgpu_device_loss import lose

    reason = webgpu_unavailable('software')
    if reason:
        pytest.skip(reason)
    enumerated = adapters_of_wgpu()
    answering = [True]

    def request(canvas, backend, fallback, power):
        if not answering[0]:
            return None
        return next((a for a in enumerated if str(a.info['backend_type']) == backend
                     and (str(a.info['adapter_type']) == 'CPU') == fallback), None)

    system, _fake, surfaces = refusing_window(monkeypatch, request)
    system.open(ContextDefinition(api='webgpu', size=(32, 24), webgpuAdapter='software', vsync=True))
    try:
        assert presentable.request_for is request
        lose(system.device)
        answering[0] = False
        assert system.liveDevice() is None
        assert len(surfaces) == 1 and not system.isOpen()
    finally:
        system.release()


def test_the_main_loop_ending_destroys_the_window_dispatches_the_display_events_and_terminates_glfw(opened):
    system, fake, _surface, _context = opened
    fake.closing = True
    fake.calls.clear()
    system.mainLoop()
    assert fake.destroyed == ['the-window']
    assert fake.calls == ['destroy_window', 'poll_events', 'terminate']


class Canvas:
    """Stands for wgpu's canvas context, which owns the window's native surface until it is released."""

    def __init__(self, calls):
        self.calls = calls

    def _release(self):
        self.calls.append('release_canvas')


def open_with_canvas(monkeypatch):
    """The window system open over a stand-in GLFW and a canvas that records its release in the stand-in's ``calls``."""
    from OpenGLContext.contextdefinition import ContextDefinition
    from OpenGLContext.windowsystem import glfw as glfwsystem
    from OpenGLContext.windowsystem import webgpuwindow

    reason = webgpu_unavailable()
    if reason:
        pytest.skip(reason)
    fake = FakeGLFW()
    monkeypatch.setattr(webgpuwindow, 'glfw', fake)
    monkeypatch.setattr(glfwsystem, 'glfw', fake)
    monkeypatch.setattr(webgpuwindow.WebGPUGLFWWindowSystem, 'canvasFactory', staticmethod(lambda info: Canvas(fake.calls)))
    monkeypatch.setattr(webgpuwindow.WebGPUGLFWWindowSystem, 'surfaceFactory',
                        staticmethod(lambda device, info, canvas: FakeSurface(device, formats=(TextureFormat.BGRA8_UNORM,))))
    context = StubContext()
    system = webgpuwindow.WebGPUGLFWWindowSystem(context)
    context.system = system
    system.open(ContextDefinition(api='webgpu', size=(32, 24), windowsystem='webgpu-glfw', vsync=True))
    return system, fake


def test_releasing_gives_the_canvas_surface_back_before_the_window_and_before_glfw_ends(monkeypatch):
    """Mesa's layer holds objects on the display for as long as the native surface lives, and the display closes with GLFW."""
    system, fake = open_with_canvas(monkeypatch)
    fake.closing = True
    system.mainLoop()
    assert fake.calls == ['release_canvas', 'destroy_window', 'poll_events', 'terminate']


def test_releasing_leaves_nothing_holding_the_canvas_the_surface_the_presenter_or_the_device(monkeypatch):
    """A holder that survives release is freed by the cycle collector, which may run after GLFW has closed the display."""
    import gc
    import weakref

    system, _fake = open_with_canvas(monkeypatch)
    system.swap()
    held = {
        'canvas': weakref.ref(system.canvas),
        'surface': weakref.ref(system.presenter.surface),
        'presenter': weakref.ref(system.presenter),
        'device': weakref.ref(system.device),
    }
    # The collector is off so that only reference counts can free them.
    collecting = gc.isenabled()
    gc.disable()
    try:
        system.release()
        alive = sorted(name for name, ref in held.items() if ref() is not None)
    finally:
        if collecting:
            gc.enable()
    assert alive == []
