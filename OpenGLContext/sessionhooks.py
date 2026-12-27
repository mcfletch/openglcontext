"""A context's session record, and what its main loop calls each pass.

:class:`SessionHooks` holds the recording or replay of a session
(:mod:`OpenGLContext.telemetry`) and answers for the marks an application makes
on it; it also runs the render queue and charges the loop's phases. A
:class:`~OpenGLContext.context.Context` keeps one as ``context.sessionHooks``.
It opens no window and makes no graphics call.
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from typing import TYPE_CHECKING, Any, Optional, Union

if TYPE_CHECKING:
    from OpenGLContext.telemetry.record import ReplaySession, SessionRecording

log = logging.getLogger(__name__)

__all__ = ['SessionHooks']


class SessionHooks:
    """The session record and per-frame hooks of one context.

    ``context`` is what the telemetry records and replays into, and where the
    ``renderQueue``, ``loopTrace`` and ``stallJournal`` are read from; a context
    without one of them does that much less. ``changed()`` is called after a
    session has been started or stopped here.
    """

    #: The recording or replay in progress, or None.
    session: Optional[Union['SessionRecording', 'ReplaySession']] = None

    def __init__(self, context: Any, changed: Callable[[], None]) -> None:
        self.context = context
        self.changed = changed

    def install(self) -> None:
        """Record or replay, if the environment asked for one."""
        from OpenGLContext import telemetry  # noqa: PLC0415 read when a context is built

        self.session = telemetry.install(self.context)

    def start(self, path: Optional[str] = None, **named: Any) -> 'SessionRecording':
        """Finish any session in progress and record to ``path`` (None for a dated default)."""
        from OpenGLContext import telemetry  # noqa: PLC0415 only a recorded session needs it

        self.stop()
        session = telemetry.start(self.context, path, **named)
        self.changed()
        return session

    def stop(self, reason: str = 'stopped') -> None:
        """Finish any recording or replay in progress."""
        session = self.session
        if session is None:
            return
        try:
            session.close(reason)
        except Exception:
            log.debug('could not close the session recording', exc_info=True)
        self.session = None
        self.changed()

    def mark(self, name: str, /, **fields: Any) -> None:
        """Note ``name`` in the session, where there is one."""
        if self.session is not None:
            self.session.mark(name, **fields)

    def reached(self, name: str) -> bool:
        """Whether the session is at the point a recording made ``name``; True with no session."""
        return True if self.session is None else self.session.reached(name)

    def overdue(self, name: str) -> bool:
        """Whether a recording had made ``name`` by this frame; False with no session."""
        return False if self.session is None else self.session.overdue(name)

    def run_queue(self) -> int:
        """Make the calls queued on the context's render queue, and return how many were made."""
        queue = getattr(self.context, 'renderQueue', None)
        return queue.run() if queue is not None else 0

    def run_frame_hooks(self) -> None:
        """Run the render queue's per-frame hooks."""
        queue = getattr(self.context, 'renderQueue', None)
        if queue is not None:
            queue.frame()

    def phase(self, name: str) -> AbstractContextManager[None]:
        """A block charged to the loop trace's phase ``name``, or to nothing where there is no trace."""
        trace = getattr(self.context, 'loopTrace', None)
        return nullcontext() if trace is None else trace.phase(name)

    def close_journals(self, reason: str) -> None:
        """Finish the stall journal and any session record, for ``reason``."""
        journal = getattr(self.context, 'stallJournal', None)
        if journal is not None:
            journal.close()
        self.stop(reason)
