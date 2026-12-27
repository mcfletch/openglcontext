"""The pick events waiting for a selection render, and the delivery of those in flight.

A pick request arrives outside the frame, with no context current, so it is held
until a render pass reads it. :class:`PickQueue` holds them for a
:class:`~OpenGLContext.context.Context`, as ``context.pickQueue``; it makes no
graphics call.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

__all__ = ['PickQueue', 'mouse_motion_wanted']


class PickQueue:
    """One context's queued pick events.

    ``route(event)`` records which view an event belongs to, and
    ``definition()`` is the context definition whose ``pickEnabled`` says
    whether events are held, or None.
    """

    def __init__(self, route: Callable[[Any], Any], definition: Callable[[], Any]) -> None:
        self.route = route
        self.definition = definition
        #: The events the next selection render reads, by ``(type, pick key)``.
        self.events: dict[tuple[str, Any], Any] = {}

    def add(self, event: Any) -> None:
        """Route ``event``, and hold it where picking is enabled."""
        self.route(event)
        definition = self.definition()
        if definition is not None and not definition.pickEnabled:
            return
        key = getattr(event, 'getPickKey', event.getKey)()
        self.events[(event.type, key)] = event

    def flush(self, drawing_pass: Any, cascade: Callable[[], Any]) -> int:
        """Deliver the picks ``drawing_pass`` has in flight, and return how many readbacks it waited for.

        ``cascade()`` then empties the event queue that a click dispatched
        while drawing went onto.
        """
        flush = getattr(drawing_pass, 'flushAsyncPicks', None)
        delivered: int = flush() if flush is not None else 0
        cascade()
        return delivered


def mouse_motion_wanted(is_capturing: Callable[[str], Any], observers_of: Callable[[str], Any],
                        event_manager: Callable[[str], Any]) -> bool:
    """Whether anything would hear a ``mousemove``, ``mousein`` or ``mouseout``.

    A captured type counts: ``captureEvents`` puts a manager in the slot and
    registers nothing with the dispatcher, and that is how a drag hears its own
    movement.
    """
    for event_type in ('mousemove', 'mousein', 'mouseout'):
        if is_capturing(event_type) or observers_of(event_type):
            return True
        manager = event_manager(event_type)
        if manager is not None and manager.hasReceivers():
            return True
    return False
