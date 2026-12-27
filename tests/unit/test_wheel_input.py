"""A wheel notch has to reach the widget under the pointer.

A notch is spelled as a press and release of a button no physical mouse has --
``WHEEL_UP`` and ``WHEEL_DOWN``, the X11 numbering used throughout
OpenGLContext -- so it travels the same route as a click: a pick event carrying
a pick point, then :meth:`OverlayStackMixin.overlaySinks`, which turns the pair into
one call on the panel under the pointer.

Every window system has to produce that spelling, and they do not agree on how the
wheel arrives.  GLUT reports it as those buttons already.  GLFW has a callback
of its own reporting offsets rather than buttons, and on a touchpad reports
fractions of one, where a notch is the sum of a stream of them.
"""

import pytest

from OpenGLContext.events.pickqueue import PickQueue
from OpenGLContext.context import Context, ContextCore
from OpenGLContext.events import glutevents, pygameevents
from OpenGLContext.events.inputstate import InputState
from OpenGLContext.events.mouseevents import WHEEL_DOWN, WHEEL_UP
from OpenGLContext.ui.metrics import FontMetrics
from OpenGLContext.ui.overlay import OverlayStackMixin
from OpenGLContext.ui.panel import Panel
from OpenGLContext.ui.scroll import ScrollViewport
from OpenGLContext.ui.widgets import Button, Label

glfw = pytest.importorskip('glfw')
from OpenGLContext.events import glfwevents  # needs glfw
from OpenGLContext.windowsystem import glfw as glfwsystem
from OpenGLContext.windowsystem.glfw import GLFWWindowSystem

VIEWPORT = (800, 600)


def mock_glfw(monkeypatch, cursor=(100.0, 100.0), window=VIEWPORT,
              framebuffer=VIEWPORT):
    monkeypatch.setattr(glfwsystem.glfw, 'get_window_size', lambda _w: window)
    monkeypatch.setattr(glfwsystem.glfw, 'get_framebuffer_size',
                        lambda _w: framebuffer)
    monkeypatch.setattr(glfwsystem.glfw, 'get_cursor_pos', lambda _w: cursor)


class GLFWRecorder:
    """Enough of a context to drive a GLFW window system and keep the events."""

    currentPass = None

    def __init__(self):
        self.picked = []
        self.windowsystem = GLFWWindowSystem(self)

    def getViewPort(self):
        return VIEWPORT

    def addPickEvent(self, event):
        self.picked.append(event)

    def triggerPick(self):
        pass

    def buttons(self):
        """The (button, state) pairs the window system produced, in order."""
        return [(event.button, event.state) for event in self.picked]


@pytest.fixture
def recorder(monkeypatch):
    mock_glfw(monkeypatch)
    return GLFWRecorder()


class TestTheGLFWWindowSystemReportsNotches:
    """GLFW's scroll callback has to become the buttons the rest expects."""

    def test_the_scroll_callback_is_registered(self, monkeypatch):
        """Nothing else can be right if the platform is never asked."""
        registered = {}
        for name in ('key', 'char', 'mouse_button', 'cursor_pos',
                     'framebuffer_size', 'window_close', 'window_focus',
                     'scroll'):
            monkeypatch.setattr(
                glfwsystem.glfw, 'set_%s_callback' % name,
                lambda _window, callback, name=name: registered.__setitem__(
                    name, callback))
        windowsystem = GLFWRecorder().windowsystem
        windowsystem.window = object()
        windowsystem.bindCallbacks()
        assert 'scroll' in registered

    def test_the_registered_callback_reaches_the_handler(self, monkeypatch):
        mock_glfw(monkeypatch)
        seen = []
        monkeypatch.setattr(
            glfwsystem.glfw, 'set_scroll_callback',
            lambda _window, callback: seen.append(callback))
        for name in ('key', 'char', 'mouse_button', 'cursor_pos',
                     'framebuffer_size', 'window_close', 'window_focus'):
            monkeypatch.setattr(glfwsystem.glfw, 'set_%s_callback' % name,
                                lambda _window, _callback: None)
        recorder = GLFWRecorder()
        windowsystem = recorder.windowsystem
        windowsystem.window = object()
        windowsystem.bindCallbacks()
        seen[0](windowsystem.window, 0.0, 1.0)
        assert recorder.buttons() == [(WHEEL_UP, 1), (WHEEL_UP, 0)]

    def test_scrolling_up_is_a_press_and_release_of_the_up_button(
            self, recorder):
        recorder.windowsystem.onScroll(object(), 0.0, 1.0)
        assert recorder.buttons() == [(WHEEL_UP, 1), (WHEEL_UP, 0)]

    def test_scrolling_down_is_the_down_button(self, recorder):
        recorder.windowsystem.onScroll(object(), 0.0, -1.0)
        assert recorder.buttons() == [(WHEEL_DOWN, 1), (WHEEL_DOWN, 0)]

    def test_a_notch_carries_the_pointer_as_its_pick_point(self, monkeypatch):
        """The widget scrolled is the one under the pointer, so it must know."""
        mock_glfw(monkeypatch, cursor=(120.0, 40.0))
        recorder = GLFWRecorder()
        recorder.windowsystem.onScroll(object(), 0.0, 1.0)
        assert recorder.picked[0].pickPoint == (120, 600 - 40)

    def test_the_pick_point_is_in_framebuffer_pixels(self, monkeypatch):
        """As for a click: a scaled display reports the cursor in logical ones."""
        mock_glfw(monkeypatch, cursor=(100.0, 50.0), window=(800, 600),
                  framebuffer=(1600, 1200))
        recorder = GLFWRecorder()
        recorder.getViewPort = lambda: (1600, 1200)
        recorder.windowsystem.onScroll(object(), 0.0, -1.0)
        assert recorder.picked[0].pickPoint == (200, 1200 - 100)

    def test_several_lines_at_once_are_several_notches(self, recorder):
        recorder.windowsystem.onScroll(object(), 0.0, 3.0)
        assert recorder.buttons() == [(WHEEL_UP, 1), (WHEEL_UP, 0)] * 3

    def test_a_horizontal_scroll_alone_does_nothing(self, recorder):
        """There is nothing in the interface that scrolls sideways."""
        recorder.windowsystem.onScroll(object(), 1.0, 0.0)
        assert recorder.buttons() == []


class TestATouchpadScrollsSmoothly:
    """A touchpad reports a fraction of a notch at a time, not a detent.

    Summed, so a slow drag still scrolls once it has asked for a whole notch
    and a fast one scrolls no further than it was pushed.
    """

    def test_a_fraction_of_a_notch_does_not_scroll_yet(self, recorder):
        recorder.windowsystem.onScroll(object(), 0.0, 0.3)
        assert recorder.buttons() == []

    def test_fractions_add_up_to_a_notch(self, recorder):
        for _ in range(4):
            recorder.windowsystem.onScroll(object(), 0.0, 0.3)
        assert recorder.buttons() == [(WHEEL_UP, 1), (WHEEL_UP, 0)]

    def test_the_remainder_is_kept_rather_than_dropped(self, recorder):
        """Ten tenths are one notch however they were delivered."""
        for _ in range(10):
            recorder.windowsystem.onScroll(object(), 0.0, 0.1)
        assert recorder.buttons() == [(WHEEL_UP, 1), (WHEEL_UP, 0)]

    def test_fractions_downward_scroll_downward(self, recorder):
        for _ in range(4):
            recorder.windowsystem.onScroll(object(), 0.0, -0.3)
        assert recorder.buttons() == [(WHEEL_DOWN, 1), (WHEEL_DOWN, 0)]

    def test_turning_back_does_not_bank_the_remainder(self, recorder):
        """Otherwise a jitter over the pad scrolls the way it is not moving."""
        for _ in range(3):
            recorder.windowsystem.onScroll(object(), 0.0, 0.3)
        for _ in range(3):
            recorder.windowsystem.onScroll(object(), 0.0, -0.3)
        assert recorder.buttons() == []


class TestTheGLUTWindowSystemReportsNotches:
    """GLUT names the wheel with the buttons already; it must keep them."""

    class Context:
        currentPass = None

        def getViewPort(self):
            return VIEWPORT

    def event(self, button, state):
        return glutevents.GLUTMouseButtonEvent(self.Context(), button, state,
                                               10, 10)

    def test_a_notch_keeps_its_button_number(self):
        """Collapsed to -1 it is not a notch any more, it is a stray click."""
        assert self.event(WHEEL_UP, 0).button == WHEEL_UP
        assert self.event(WHEEL_DOWN, 0).button == WHEEL_DOWN

    def test_a_notch_is_not_a_held_button(self):
        """No wheel is ever down, so a drag started by one would never end."""
        before = list(glutevents.GLUTXEvent.CURRENTBUTTONSTATES)
        self.event(WHEEL_UP, 0)
        assert glutevents.GLUTXEvent.CURRENTBUTTONSTATES == before

    def test_a_button_that_is_neither_is_still_refused(self, caplog):
        event = self.event(11, 0)
        assert event.button == -1
        assert 'Unrecognized button' in caplog.text


class TestThePygameWindowSystemReportsNotches:
    """Pygame numbers every button one higher, the wheel included."""

    pygame = pytest.importorskip('pygame')

    @pytest.fixture(autouse=True)
    def display(self, monkeypatch):
        """Modifier state comes from SDL, which wants a video driver first."""
        monkeypatch.setenv('SDL_VIDEODRIVER', 'dummy')
        self.pygame.display.init()
        yield
        self.pygame.display.quit()

    class Context:
        currentPass = None

        def getViewPort(self):
            return VIEWPORT

    class Event:
        def __init__(self, button):
            self.button = button
            self.pos = (10, 10)

    def event(self, button, state=1):
        return pygameevents.PygameMouseButtonEvent(
            self.Context(), self.Event(button), state)

    def test_a_notch_lands_on_the_wheel_buttons(self):
        assert self.event(4).button == WHEEL_UP
        assert self.event(5).button == WHEEL_DOWN

    def test_a_notch_is_not_a_held_button(self):
        before = list(pygameevents.PygameXEvent.CURRENTBUTTONSTATES)
        self.event(4)
        assert pygameevents.PygameXEvent.CURRENTBUTTONSTATES == before

    def test_a_notch_is_not_worth_a_warning(self, caplog):
        """One per notch would bury a log under an ordinary scroll."""
        self.event(4)
        self.event(5)
        assert 'Unrecognised button' not in caplog.text

    def test_a_button_that_is_neither_is_still_reported(self, caplog):
        self.event(11)
        assert 'Unrecognised button' in caplog.text


class TestEveryNotchSurvivesTheFrame:
    """The pick queue keeps one event per button and state, and must not here.

    Two clicks of one button in a frame are the same question asked twice and
    the last answer is the only one worth having.  Two notches of the wheel are
    two lines, and a frame that arrives with three notches in it -- an ordinary
    flick, since scrolling is reported far faster than frames are drawn -- has
    to scroll three.
    """

    class Queue:
        """The context's own pick queue and the router that fills it."""

        contextDefinition = None
        viewLayout = None
        addPickEvent = Context.addPickEvent
        getViewLayout = ContextCore.getViewLayout
        routeEvent = Context.routeEvent

        def __init__(self):
            self.pickQueue = PickQueue(route=self.routeEvent, definition=lambda: None)

    def notch(self, queue, button=WHEEL_UP):
        queue.addPickEvent(glfwevents.GLFWMouseButtonEvent(
            _Viewport(), button, 1, 10, 10))

    def test_three_notches_in_one_frame_are_three_notches(self):
        queue = self.Queue()
        for _ in range(3):
            self.notch(queue)
        assert len(queue.pickQueue.events) == 3

    def test_a_click_repeated_in_one_frame_is_still_one_click(self):
        """The wheel is the exception; nothing else changes about the queue."""
        queue = self.Queue()
        for _ in range(3):
            self.notch(queue, button=0)
        assert len(queue.pickQueue.events) == 1

    def test_a_notch_up_is_not_confused_with_a_notch_down(self):
        queue = self.Queue()
        self.notch(queue, WHEEL_UP)
        self.notch(queue, WHEEL_DOWN)
        assert len(queue.pickQueue.events) == 2


class _Viewport:
    """A stand-in context for building an event: only the viewport is read."""

    currentPass = None

    def getViewPort(self):
        return VIEWPORT


class WheelContext(OverlayStackMixin):
    """A context wired as the real one is: GLFW's events into an overlay.

    ``addPickEvent`` dispatches at once, standing in for the selection pass,
    which is what delivers a pick event to ``ProcessEvent`` in a running frame.
    """

    currentPass = None

    def __init__(self):
        self.inputState = InputState()
        self.dispatched = []
        self.windowsystem = GLFWWindowSystem(self)

    def getViewPort(self):
        return VIEWPORT

    def getInputState(self):
        return self.inputState

    def triggerRedraw(self, force=0):
        pass

    def suspendPointerCapture(self, suspend):
        pass

    def hasMouseMoveHandlers(self):
        return False

    def overlayMetrics(self):
        return FontMetrics(8, 16, 2)

    def addPickEvent(self, event):
        self.ProcessEvent(event)

    def triggerPick(self):
        pass

    def ProcessEvent(self, event):
        handled = self.overlaySinks(event)
        if not handled:
            self.dispatched.append(event)
        return event


class TestTheWheelScrollsThePanelUnderIt:
    """The whole path, from the platform callback to the scrolled content."""

    @pytest.fixture
    def context(self, monkeypatch):
        mock_glfw(monkeypatch, cursor=(400.0, 300.0))
        return WheelContext()

    @pytest.fixture
    def view(self, context):
        view = ScrollViewport(name='view', flex=1,
                              children=[Label(text='line\n' * 80)])
        context.pushOverlay(Panel(fill=True, children=[view]))
        return view

    def test_a_notch_down_scrolls_the_content_down(self, context, view):
        context.windowsystem.onScroll(object(), 0.0, -1.0)
        assert view.scroll > 0

    def test_a_notch_up_scrolls_it_back(self, context, view):
        context.windowsystem.onScroll(object(), 0.0, -3.0)
        scrolled = view.scroll
        context.windowsystem.onScroll(object(), 0.0, 1.0)
        assert 0 < view.scroll < scrolled

    @pytest.mark.usefixtures('view')
    def test_the_world_never_sees_the_notch(self, context):
        """A wheel the interface used must not also turn the player's view."""
        context.windowsystem.onScroll(object(), 0.0, -1.0)
        assert context.dispatched == []

    def test_a_notch_does_not_press_the_widget_under_the_pointer(
            self, context):
        """A notch is not a click, whatever button number carries it."""
        pressed = []
        button = Button(text='Ok', name='ok')
        button.on_activate = lambda widget: pressed.append(widget)
        context.pushOverlay(Panel(fill=True, children=[button]))
        context.windowsystem.onScroll(object(), 0.0, -1.0)
        assert pressed == []


class TestSayingWhatTheWheelReported:
    """A notch that arrives twice cannot be diagnosed without seeing it.

    Backends disagree about how a wheel reaches an application, and a
    compositor that reports one physical detent twice is indistinguishable
    from a fast flick *unless* somebody can see the offsets themselves. So the
    translation can be asked to say what it was given, which is what turns "the
    wheel skips a weapon" into a number.
    """

    def recorder(self, monkeypatch):
        mock_glfw(monkeypatch)
        return GLFWRecorder()

    def test_it_is_silent_unless_it_is_asked(self, monkeypatch, caplog):
        monkeypatch.delenv(glfwsystem.WHEEL_DEBUG_ENV, raising=False)
        made = self.recorder(monkeypatch)
        with caplog.at_level('INFO', logger=glfwsystem.log.name):
            made.windowsystem.onScroll(object(), 0.0, 1.0)
        assert not [r for r in caplog.records if 'wheel' in r.getMessage()]

    def test_a_spelled_out_no_is_silent(self, monkeypatch, caplog):
        monkeypatch.setenv(glfwsystem.WHEEL_DEBUG_ENV, '0')
        made = self.recorder(monkeypatch)
        with caplog.at_level('INFO', logger=glfwsystem.log.name):
            made.windowsystem.onScroll(object(), 0.0, 1.0)
        assert not [r for r in caplog.records if 'wheel' in r.getMessage()]

    def test_asked_it_reports_the_offset_and_the_notches(self, monkeypatch,
                                                          caplog):
        monkeypatch.setenv(glfwsystem.WHEEL_DEBUG_ENV, '1')
        made = self.recorder(monkeypatch)
        with caplog.at_level('INFO', logger=glfwsystem.log.name):
            made.windowsystem.onScroll(object(), 0.0, 1.0)
        said = ' '.join(r.getMessage() for r in caplog.records)
        assert 'wheel' in said and '1.0' in said

    def test_it_reports_a_notch_that_produced_nothing_too(self, monkeypatch,
                                                           caplog):
        """A fraction of a detent is the other half of the story."""
        monkeypatch.setenv(glfwsystem.WHEEL_DEBUG_ENV, '1')
        made = self.recorder(monkeypatch)
        with caplog.at_level('INFO', logger=glfwsystem.log.name):
            made.windowsystem.onScroll(object(), 0.0, 0.25)
        assert [r for r in caplog.records if 'wheel' in r.getMessage()]


class TestADetentIsNotAlwaysOne:
    """How much a wheel reports for one physical click is the platform's business.

    GLFW reports scrolling as a continuous offset and gives no count of
    detents, and what one detent comes to differs: X11 reports 1.0, while
    GLFW's Wayland backend divides the protocol's 15.0 by ten and reports
    **1.5**. Code that took 1.0 for a detent turned every other click of such
    a wheel into two notches -- 1.5 is one notch and half a one carried, then
    1.5 more makes 2.0 and fires twice -- which is a menu that skips every
    other entry and a weapon wheel that jumps two.
    """

    def test_a_detent_of_one_and_a_half_is_one_notch(self, recorder):
        recorder.windowsystem.onScroll(object(), 0.0, 1.5)
        assert recorder.buttons() == [(WHEEL_UP, 1), (WHEEL_UP, 0)]

    def test_and_the_next_one_is_one_notch_too(self, recorder):
        """The bug in one line: the second click used to send two."""
        for _ in range(4):
            recorder.windowsystem.onScroll(object(), 0.0, 1.5)
        assert recorder.buttons().count((WHEEL_UP, 1)) == 4

    def test_two_detents_in_one_report_are_two_notches(self, recorder):
        recorder.windowsystem.onScroll(object(), 0.0, 1.5)
        recorder.buttons().clear()
        recorder.picked.clear()
        recorder.windowsystem.onScroll(object(), 0.0, 3.0)
        assert recorder.buttons().count((WHEEL_UP, 1)) == 2

    def test_a_platform_whose_detent_is_one_is_unchanged(self, recorder):
        for _ in range(3):
            recorder.windowsystem.onScroll(object(), 0.0, 1.0)
        assert recorder.buttons().count((WHEEL_UP, 1)) == 3

    def test_a_burst_of_three_on_such_a_platform_is_still_three(self, recorder):
        recorder.windowsystem.onScroll(object(), 0.0, 3.0)
        assert recorder.buttons().count((WHEEL_UP, 1)) == 3

    def test_the_size_is_learned_in_either_direction(self, recorder):
        recorder.windowsystem.onScroll(object(), 0.0, -1.5)
        assert recorder.buttons() == [(WHEEL_DOWN, 1), (WHEEL_DOWN, 0)]

    def test_a_touchpad_is_still_summed(self, recorder):
        """A fraction of a detent is not evidence about the detent's size."""
        for _ in range(4):
            recorder.windowsystem.onScroll(object(), 0.0, 0.3)
        assert recorder.buttons() == [(WHEEL_UP, 1), (WHEEL_UP, 0)]

    def test_a_wheel_does_not_inherit_a_touchpad_remainder(self, recorder):
        """Half a drag over a pad must not turn the next click into two."""
        recorder.windowsystem.onScroll(object(), 0.0, 0.3)
        recorder.windowsystem.onScroll(object(), 0.0, 1.5)
        assert recorder.buttons().count((WHEEL_UP, 1)) == 1
