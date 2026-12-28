"""A redraw asked for while a context is still starting up
(:meth:`OpenGLContext.context.Context.DoInit`).

``triggerRedraw(1)`` means "draw now if you can", and during ``OnInit`` a
context *can*: it is on the context thread and it is not drawing.  So it did --
re-entering ``OnDraw`` in the middle of initialisation, against a scenegraph
that did not exist yet, and then blocking in the buffer swap.

Anything that asks is ordinary code: ``ScreenMixin.addHUDLayer`` requests a
frame, and adding a HUD in ``OnInit`` is exactly what the documentation tells an
application to do.  So the fix belongs here rather than in each caller: requests
made during start-up are remembered and satisfied by the first real frame.
"""
import threading

import pytest

from OpenGLContext import context as context_module


class _Context(context_module.Context):
    """A context with the GL and the window taken out.

    ``Context.__init__`` builds a window; this stands in for one that has
    already been built and is about to be initialised.
    """

    def __init__(self, work):
        self.drawn = 0
        self.work = work
        self.currentDepth = 0
        self.redrawRequest = threading.Event()

    def setCurrent(self):
        pass

    def unsetCurrent(self):
        pass

    def OnInit(self):
        self.work(self)

    def OnDraw(self, *_args, **_named):
        self.drawn += 1
        return 1


def _stayOnThisThread(monkeypatch):
    """``triggerRedraw`` only draws on the context thread; say we are on it."""
    monkeypatch.setattr(context_module, 'inContextThread', lambda: True)


class TestARedrawAskedForDuringStartUp:
    def test_it_does_not_draw_before_initialisation_has_finished(self, monkeypatch):
        _stayOnThisThread(monkeypatch)
        held = _Context(lambda self: self.triggerRedraw(1))
        held.DoInit()
        assert held.drawn == 0, 'drew against a half-built context'

    def test_the_request_is_remembered_rather_than_dropped(self, monkeypatch):
        """The first real frame still happens; it is only deferred."""
        _stayOnThisThread(monkeypatch)
        held = _Context(lambda self: self.triggerRedraw(1))
        held.DoInit()
        assert held.shouldRedraw() is True

    def test_deferral_ends_with_initialisation(self, monkeypatch):
        _stayOnThisThread(monkeypatch)
        held = _Context(lambda _self: None)
        held.DoInit()
        held.triggerRedraw(1)
        assert held.drawn == 1

    def test_deferral_ends_even_if_initialisation_fails(self, monkeypatch):
        """A context that failed to start must still be able to draw a message."""
        _stayOnThisThread(monkeypatch)

        def explode(_self):
            raise RuntimeError('no model')
        held = _Context(explode)
        with pytest.raises(RuntimeError, match='no model'):
            held.DoInit()
        assert held.deferRedraw is False

    def test_a_context_that_asks_for_nothing_draws_nothing(self, monkeypatch):
        _stayOnThisThread(monkeypatch)
        held = _Context(lambda _self: None)
        held.DoInit()
        assert held.drawn == 0

    def test_a_context_that_already_defers_goes_on_deferring(self, monkeypatch):
        """Deferral is a property of the loop, and start-up only borrows it.

        A backend's ``MainLoop`` sets ``deferRedraw`` for the whole session, and
        a host embedding a context sets it for the same reason; ``wxContext``
        runs ``DoInit`` from inside that loop, on the first paint.  A context
        that was deferring before initialisation is still deferring after it.
        """
        _stayOnThisThread(monkeypatch)
        held = _Context(lambda _self: None)
        held.deferRedraw = True
        held.DoInit()
        assert held.deferRedraw is True
        held.triggerRedraw(1)
        assert held.drawn == 0, 'rendered in the handler, where the loop draws'


class _LockingContext(_Context):
    """A context whose current-ness is held the way the real one holds it: for as long as it is current, under the process's context lock."""

    def setCurrent(self):
        context_module.contextLock.acquire()

    def unsetCurrent(self):
        context_module.contextLock.release()


class TestAnotherThreadAsksForARedrawWhileTheContextIsCurrent:
    """A loader thread that finishes an image asks for a frame, and
    ``OnInit`` may be waiting for exactly that loader (``wait_for_idle``)."""

    @pytest.mark.parametrize('asking', ['triggerRedraw', 'triggerPick'])
    def test_the_asking_thread_is_not_held_until_initialisation_ends(self, asking):
        outcome = {}

        def init(held):
            asker = threading.Thread(target=getattr(held, asking), daemon=True)
            asker.start()
            asker.join(5.0)
            outcome['finished'] = not asker.is_alive()
            outcome['requested'] = held.redrawRequest.is_set()

        held = _LockingContext(init)
        held.DoInit()

        assert outcome == {'finished': True, 'requested': True}
