"""Tests for disabling scenegraph pick-renders via ContextDefinition.pickEnabled.

Pure/headless: exercises the env default, the field, and the addPickEvent gate
without needing a GL context.
"""
from OpenGLContext.events.pickqueue import PickQueue
from OpenGLContext import contextdefinition as cd
from OpenGLContext.context import Context, ContextCore


class _FakeEvent:
    type = 'mousebutton'
    view = None

    def __init__(self, key=(10, 20)):
        self._key = key

    def getKey(self):
        return self._key


class _StubContext:
    """Just enough of a Context to drive addPickEvent in isolation.

    The event is routed to a view before the gate is consulted, so the stub
    carries the context's layout and router.
    """

    viewLayout = None
    getViewLayout = ContextCore.getViewLayout
    routeEvent = Context.routeEvent

    def __init__(self, definition):
        self.contextDefinition = definition
        self.pickQueue = PickQueue(route=self.routeEvent, definition=lambda: self.contextDefinition)


class TestPickingDefault:
    def test_enabled_by_default(self):
        assert cd._get_default_picking() is True  # noqa: SLF001 the pickEnabled field's default, which the environment sets
        assert bool(cd.ContextDefinition().pickEnabled) is True

    def test_env_disables(self, monkeypatch):
        for v in ('0', 'off', 'false', 'no', 'none'):
            monkeypatch.setenv('OPENGLCONTEXT_PICKING', v)
            assert cd._get_default_picking() is False, v  # noqa: SLF001 the pickEnabled field's default, which the environment sets

    def test_a_blank_variable_is_the_default(self, monkeypatch):
        """What an unexported shell variable expands to: the same as unset."""
        monkeypatch.setenv('OPENGLCONTEXT_PICKING', '')
        assert cd._get_default_picking() is True  # noqa: SLF001 the pickEnabled field's default, which the environment sets

    def test_env_enables(self, monkeypatch):
        for v in ('1', 'on', 'true', 'yes'):
            monkeypatch.setenv('OPENGLCONTEXT_PICKING', v)
            assert cd._get_default_picking() is True, v  # noqa: SLF001 the pickEnabled field's default, which the environment sets

    def test_field_settable(self):
        d = cd.ContextDefinition()
        d.pickEnabled = False
        assert bool(d.pickEnabled) is False


class TestAddPickEventGate:
    def test_records_when_enabled(self):
        d = cd.ContextDefinition()
        d.pickEnabled = True
        ctx = _StubContext(d)
        Context.addPickEvent(ctx, _FakeEvent())
        assert len(ctx.pickQueue.events) == 1

    def test_dropped_when_disabled(self):
        d = cd.ContextDefinition()
        d.pickEnabled = False
        ctx = _StubContext(d)
        Context.addPickEvent(ctx, _FakeEvent())
        assert ctx.pickQueue.events == {}

    def test_records_when_definition_missing(self):
        # A context created before its definition is attached must still record
        # events (back-compat: the old behaviour was unconditional).
        ctx = _StubContext(None)
        Context.addPickEvent(ctx, _FakeEvent())
        assert len(ctx.pickQueue.events) == 1

    def test_an_event_offering_no_pick_key_is_keyed_as_it_always_was(self):
        """`_FakeEvent` has only `getKey`, as an event outside the tree may."""
        ctx = _StubContext(None)
        event = _FakeEvent(key=(7, 8))
        Context.addPickEvent(ctx, event)
        assert ctx.pickQueue.events == {('mousebutton', (7, 8)): event}
