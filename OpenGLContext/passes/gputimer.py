"""How long the GPU spent on a stretch of a frame, without waiting for it.

A ``GL_TIME_ELAPSED`` query's answer is ready only once the GPU has finished
the work it brackets, and asking for it sooner stalls the CPU until then.
:class:`GpuTimer` keeps a ring of queries: each frame's is issued into the next
slot, and the answer read is the newest one the driver reports ready, which is
normally the one issued :data:`DEPTH` - 1 frames ago. Nothing waits on the GPU.

The newest reading stays in :attr:`GpuTimer.milliseconds` until another
arrives. :attr:`GpuTimer.reading` counts the readings, so a caller acting on
each one acts once, and :attr:`GpuTimer.tag` is what :meth:`GpuTimer.begin`
was given for the stretch it measured: the setting that stretch was drawn
with, for a caller adjusting that setting by what it cost.

GL allows one ``GL_TIME_ELAPSED`` query at a time, so timers do not nest.

Timer queries are GL 3.3, or ``GL_EXT_timer_query`` before it, and on some
platforms an entry point resolves only through a current context. A timer whose
context has not got them (:meth:`GpuTimer.timeable`) measures nothing: the stretch it
brackets is drawn as it was, :attr:`GpuTimer.milliseconds` stays None, and a
caller reading it adapts to nothing.
"""
from __future__ import annotations

import logging
from typing import Any, Optional

from OpenGLContext.render import targets
from OpenGLContext.render.targets import TimerQuery

__all__ = ['DEPTH', 'GpuTimer']

log = logging.getLogger(__name__)

#: Queries in the ring: an answer is read this many frames, less one, after
#: the work it measures was issued.
DEPTH = 3

class GpuTimer:
    """Milliseconds of GPU time for a bracketed stretch, a frame or two late."""

    #: How many timers are between their :meth:`begin` and :meth:`end`.
    _running = 0

    @classmethod
    def busy(cls) -> bool:
        """Whether a timer is measuring: a stretch that would begin another asks first, since GL runs one timer query at
        a time.
        """
        return cls._running > 0

    @classmethod
    def reserve(cls) -> None:
        """Say that a timer query of the application's own is running, until :meth:`unreserve`.

        The stretches of a frame that time themselves skip the frame while it is, since GL runs
        one timer query at a time and a second ``glBeginQuery`` is an error.
        """
        cls._running += 1

    @classmethod
    def unreserve(cls) -> None:
        """End a :meth:`reserve`; a call with none outstanding changes nothing."""
        cls._running = max(0, cls._running - 1)

    def __init__(self, depth: int = DEPTH) -> None:
        self.depth = int(depth)
        self._queries: list[TimerQuery] = []
        self._issued: list[bool] = [False] * self.depth
        self._tags: list[Any] = [None] * self.depth
        self._next = 0
        self._open = False
        #: The newest measurement read back, in milliseconds, or None.
        self.milliseconds: Optional[float] = None
        #: How many measurements have been read back; 0 before the first.
        self.reading = 0
        #: The ``tag`` the newest measurement's :meth:`begin` was given.
        self.tag: Any = None
        #: Whether this GL has the query entry points; None until one is asked for.
        self._timeable: Optional[bool] = None

    def timeable(self) -> bool:
        """Whether this context measures GPU time (asked once).

        Where it does not, :meth:`begin` and :meth:`end` do nothing and
        :attr:`milliseconds` stays None: the stretch they bracket is drawn as
        it was, and the caller reads no measurement of it.
        """
        if self._timeable is None:
            self._timeable = targets.timer_queries_available()
            if not self._timeable:
                log.info('no GPU timing here: this context has no timer queries')
        return self._timeable

    def begin(self, tag: Any = None) -> None:
        """Start timing; everything issued until :meth:`end` is measured.

        ``tag`` comes back as :attr:`tag` with this stretch's measurement.
        Nothing is measured where :meth:`timeable` is False.
        """
        if not self.timeable():
            return
        if not self._queries:
            self._queries = targets.create_timer_queries(self.depth)
        self._collect()
        self._queries[self._next].begin()
        self._tags[self._next] = tag
        self._open = True
        GpuTimer._running += 1

    def end(self) -> None:
        """Stop timing what :meth:`begin` started."""
        if not self._open:
            return
        self._queries[self._next].end()
        self._open = False
        GpuTimer._running -= 1
        self._issued[self._next] = True
        self._next = (self._next + 1) % self.depth

    def _collect(self) -> None:
        """Read every finished query, oldest first, keeping the newest answer."""
        for step in range(self.depth):
            slot = (self._next + step) % self.depth
            if not self._issued[slot]:
                continue
            query = self._queries[slot]
            if not query.ready():
                continue
            self.milliseconds = query.nanoseconds() / 1.0e6
            self.tag = self._tags[slot]
            self.reading += 1
            self._issued[slot] = False

    def release(self) -> None:
        """Give back the queries."""
        if self._queries:
            targets.delete_timer_queries(self._queries)
        self._queries = []
        self._issued = [False] * self.depth
        if self._open:
            GpuTimer._running -= 1
        self._open = False
