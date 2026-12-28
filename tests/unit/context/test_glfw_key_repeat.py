"""Software key-repeat for the GLFW window system.

GLFW's Wayland platform (in a nested/container compositor) often never delivers
glfw.REPEAT, so holding a key would stop after the initial press -- breaking
camera navigation. The context's HeldKeyMixin synthesises repeats from PRESS..RELEASE and
disables that the moment a native repeat proves the platform delivers its own.

These tests drive a real context's event managers through a
GLFWWindowSystem headlessly (no window, no GL context) with
delay/interval set to 0 so each pumpKeyRepeats() deterministically emits one
repeat -- no real-time sleeping.
"""

from types import SimpleNamespace

import glfw
import pytest

from OpenGLContext.context import Context
from OpenGLContext.events import glfwevents
from OpenGLContext.windowsystem.glfw import GLFWWindowSystem


def _windowlessContext():
    """A real Context's event machinery on a GLFW window system with no window"""
    c = Context.__new__(Context)
    c.initializeEventManagers()
    c.windowsystem = GLFWWindowSystem(c)
    c.keyRepeatDelay = 0.0
    c.keyRepeatInterval = 0.0
    return c


@pytest.fixture
def ctx():
    c = _windowlessContext()
    counts = {'down': 0, 'up': 0}
    # Held strongly: pydispatch connects handlers with weak references.
    handlers = [
        lambda _e: counts.__setitem__('down', counts['down'] + 1),
        lambda _e: counts.__setitem__('up', counts['up'] + 1),
    ]
    c.addEventHandler('keyboard', name='<right>', state=1, function=handlers[0])
    c.addEventHandler('keyboard', name='<right>', state=0, function=handlers[1])
    c.handlers = handlers
    c.counts = counts
    try:
        yield c
    finally:
        c.addEventHandler('keyboard', name='<right>', state=1, function=None)
        c.addEventHandler('keyboard', name='<right>', state=0, function=None)


def _press(c):
    c.windowsystem.onKey(None, glfw.KEY_RIGHT, 0, glfw.PRESS, 0)


def _release(c):
    c.windowsystem.onKey(None, glfw.KEY_RIGHT, 0, glfw.RELEASE, 0)


def test_press_emits_key_down(ctx):
    _press(ctx)
    assert ctx.counts['down'] == 1
    assert ctx.counts['up'] == 0


def test_software_repeat_fires_while_held(ctx):
    _press(ctx)
    for _ in range(5):
        ctx.pumpKeyRepeats()
    # 1 press + 5 synthetic repeats
    assert ctx.counts['down'] == 6


def test_release_stops_repeat(ctx):
    _press(ctx)
    ctx.pumpKeyRepeats()
    _release(ctx)
    assert ctx.counts['up'] == 1
    down_after_release = ctx.counts['down']
    for _ in range(5):
        ctx.pumpKeyRepeats()
    assert ctx.counts['down'] == down_after_release  # no repeats once released


def test_native_repeat_disables_software_repeat(ctx):
    _press(ctx)
    ctx.windowsystem.onKey(None, glfw.KEY_RIGHT, 0, glfw.REPEAT, 0)  # native repeat
    assert ctx._nativeRepeat is True  # noqa: SLF001 whether the mixin has seen the platform's own repeat is its internal switch
    down_before = ctx.counts['down']
    for _ in range(5):
        ctx.pumpKeyRepeats()
    assert ctx.counts['down'] == down_before  # software must not double up


def test_focus_loss_clears_held_keys(ctx):
    _press(ctx)
    ctx.clearHeldKeys()
    down_before = ctx.counts['down']
    for _ in range(5):
        ctx.pumpKeyRepeats()
    assert ctx.counts['down'] == down_before


def test_focus_loss_lets_go_of_the_key(ctx):
    """Losing focus has to *release* what was held, not only forget it.

    No RELEASE arrives from the platform while the window is unfocused, so an
    application that tracks held keys itself -- a movement mode, a game's
    steering -- never learns the key came up and holds it down for ever. What
    that looks like to a player is a wheel wound to full lock that will not
    come back.
    """
    _press(ctx)
    ctx.clearHeldKeys()
    assert ctx.counts['up'] == 1


def test_letting_go_twice_only_releases_once(ctx):
    _press(ctx)
    ctx.clearHeldKeys()
    ctx.clearHeldKeys()
    assert ctx.counts['up'] == 1


def test_losing_focus_with_nothing_held_releases_nothing(ctx):
    ctx.clearHeldKeys()
    assert ctx.counts['up'] == 0


def test_pump_is_noop_when_no_key_held(ctx):
    for _ in range(5):
        ctx.pumpKeyRepeats()
    assert ctx.counts['down'] == 0


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))


class TestSpecialKeysAreNotCharacters:
    """Where a function key can be bound, and where it cannot.

    GLFW reports character input and key transitions through different
    callbacks: ``GLFWWindowSystem.onCharacter`` produces the ``keypress`` events, and a
    function key produces no character at all.  So a handler registered as
    ``addEventHandler('keypress', name='<F10>', ...)`` is silently dead -- the
    binding is accepted and never fires.  Special keys have to be bound on
    ``keyboard`` with an explicit state.
    """

    def test_a_function_key_has_a_name_in_the_key_mapping(self):
        assert glfwevents.keyboardMapping[glfw.KEY_F10] == '<F10>'

    def test_a_function_key_produces_a_keyboard_event(self):

        class Recorder(Context):
            def __init__(self):
                self.events = []
                self.initializeEventManagers()
                self.windowsystem = GLFWWindowSystem(self)

            def ProcessEvent(self, event):
                self.events.append(event)

        recorder = Recorder()
        recorder.windowsystem.onKey(None, glfw.KEY_F10, 0, glfw.PRESS, 0)
        assert [(e.type, e.name, e.state) for e in recorder.events] == [
            ('keyboard', '<F10>', 1)]

    def test_the_overlay_demo_binds_its_screens_where_they_arrive(self):
        """The demo is the worked example, so its bindings have to be right."""
        from OpenGLContext.bin import ui_demo  # noqa: PLC0415 ui_demo opens the windowing backend as it imports; only this test reads it
        bound = []
        demo = SimpleNamespace(
            skinned=False, addEventHandler=lambda kind, **named: bound.append((kind, named['name'], named['state'])),
            openSettings=None, openConsole=None, openNotice=None, askSomething=None, openBindings=None)
        ui_demo.UIDemoContext.OnInit(demo)
        assert bound == [('keyboard', key, 1) for key in ('<F10>', '<F9>', '<F8>', '<F7>', '<F6>')]
