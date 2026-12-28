"""The pick events a context holds between frames, without a window."""
from types import SimpleNamespace

from OpenGLContext.events import pickqueue


class _Event:
    type = 'mousebutton'

    def __init__(self, key):
        self.key = key

    def getKey(self):
        return self.key


def _queue(definition=None):
    routed = []
    return pickqueue.PickQueue(route=routed.append, definition=lambda: definition), routed


def test_an_event_is_routed_and_held_under_its_type_and_key():
    queue, routed = _queue()
    event = _Event((1, 2))
    queue.add(event)
    assert routed == [event]
    assert queue.events == {('mousebutton', (1, 2)): event}


def test_a_pick_key_outranks_the_key():
    queue, _ = _queue()
    event = _Event(1)
    event.getPickKey = lambda: 'notch-2'
    queue.add(event)
    assert list(queue.events) == [('mousebutton', 'notch-2')]


def test_with_picking_off_an_event_is_routed_and_not_held():
    queue, routed = _queue(SimpleNamespace(pickEnabled=False))
    queue.add(_Event(1))
    assert len(routed) == 1 and queue.events == {}


def test_flushing_waits_for_the_pass_and_then_empties_the_cascade():
    calls = []
    queue, _ = _queue()
    drawing = SimpleNamespace(flushAsyncPicks=lambda: calls.append('flush') or 2)
    assert queue.flush(drawing, lambda: calls.append('cascade')) == 2
    assert calls == ['flush', 'cascade']


def test_flushing_with_no_pass_only_empties_the_cascade():
    calls = []
    queue, _ = _queue()
    assert queue.flush(None, lambda: calls.append('cascade')) == 0
    assert calls == ['cascade']


def _wanted(capturing=(), observed=(), managed=()):
    return pickqueue.mouse_motion_wanted(
        lambda name: name in capturing, lambda name: [1] if name in observed else [],
        lambda name: SimpleNamespace(hasReceivers=lambda: name in managed))


def test_motion_is_picked_only_where_something_would_hear_it():
    assert not _wanted()
    assert not _wanted(observed=['mousebutton'])
    assert _wanted(capturing=['mousemove'])
    assert _wanted(observed=['mousein'])
    assert _wanted(managed=['mouseout'])
