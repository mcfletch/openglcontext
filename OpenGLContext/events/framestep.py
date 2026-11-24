"""The time step a simulation advances by each frame, read from a clock.

An application that advances its own simulation from ``OnIdle`` reads a clock
once a frame and advances by the time since the last reading. Two things go
with that in every such loop, and :class:`FrameStep` holds both:

- The step is at most :attr:`FrameStep.longest` seconds. A frame held up by a
  stall, a breakpoint or a window being dragged would otherwise hand the
  simulation one step as long as the stall.
- An optional :attr:`FrameStep.cap` is the shortest frame, in seconds:
  :meth:`FrameStep.wait` says how long to wait before the next one to keep to
  it, which is how an application shows what it does at a low frame rate.

Read the clock with :func:`OpenGLContext.events.systemtime.systemTime`, which
a bounded capture puts on a fixed step per frame, so a captured run advances
the same way every time.

A simulation that advances in fixed steps takes the frame's time to
:class:`FixedSteps`, which answers how many whole steps it owes and carries
what is left of a step to the next frame. The physics service counts the steps
of its world and of its characters this way.

A world that steps on a thread of its own publishes a snapshot per step at times
the frames do not choose. :class:`TickBlend` takes each frame's time and the
newest snapshot and answers how far between the last two snapshots to draw.
"""
from __future__ import annotations

from typing import Any, Optional

__all__ = ['FixedSteps', 'FrameStep', 'TickBlend']

#: Seconds of rounding a frame may fall short of a whole step by and still owe it.
_HAIR = 1e-9


class FrameStep:
    """Each frame's time step from a clock reading, with a longest step and a frame cap.

    ``start`` is the clock reading the first step is measured from; without
    one the first step is nought. ``longest`` and ``cap`` are in seconds.
    """

    def __init__(self, start: Optional[float] = None, longest: float = 0.1,
                 cap: Optional[float] = None) -> None:
        if not longest > 0.0:
            raise ValueError('the longest step must be above nought, not %r' % (longest,))
        #: The longest step :meth:`step` answers, in seconds.
        self.longest = float(longest)
        #: The shortest frame :meth:`wait` keeps to, in seconds; None for no cap.
        self.cap = cap
        self._last = start

    def step(self, now: float) -> float:
        """Seconds since the previous step, at most :attr:`longest`, never below nought."""
        last, self._last = self._last, float(now)
        if last is None:
            return 0.0
        return min(max(float(now) - last, 0.0), self.longest)

    def wait(self, now: float) -> float:
        """Seconds to wait before the next frame to keep to :attr:`cap`; nought without one."""
        if not self.cap or self._last is None:
            return 0.0
        return max(0.0, float(self.cap) - (float(now) - self._last))

    def toggle_cap(self, cap: float) -> Optional[float]:
        """Set :attr:`cap` to ``cap``, or lift it if one is set; return the cap now in force."""
        self.cap = None if self.cap else cap
        return self.cap


class FixedSteps:
    """The whole fixed steps each frame owes, with what is left of a step carried to the next.

    ``step`` is the length of one step and ``longest`` the most time one frame
    may add, both in seconds; a frame longer than ``longest`` owes the steps
    ``longest`` holds, so a stall is not caught up in a burst of steps. Both
    may be set between frames.
    """

    def __init__(self, step: float, longest: float) -> None:
        if not step > 0.0:
            raise ValueError('the step must be above nought, not %r' % (step,))
        if not longest > 0.0:
            raise ValueError('the longest time must be above nought, not %r' % (longest,))
        #: Seconds in one step.
        self.step = float(step)
        #: The most seconds one frame adds.
        self.longest = float(longest)
        #: Seconds carried toward the next step, from 0 up to one step.
        self.remainder = 0.0

    def owed(self, dt: float) -> int:
        """Add ``dt`` seconds and answer how many whole steps are due; negative time, and a
        time that is not a number, add none."""
        given = float(dt)
        held = min(self.remainder + (given if given > 0.0 else 0.0), self.longest)
        steps = 0
        while held >= self.step * (1.0 - _HAIR):
            held = max(held - self.step, 0.0)
            steps += 1
        self.remainder = held
        return steps

    @property
    def alpha(self) -> float:
        """How far through the next step the remainder is, 0 to 1."""
        return min(self.remainder / self.step, 1.0)

    def drop(self) -> None:
        """Forget the part step carried over, so the next frame starts on a whole step."""
        self.remainder = 0.0


class TickBlend:
    """Where a frame is drawn between the two newest snapshots of a world stepping on its own.

    A snapshot has a ``tick`` (its step's number) and a ``time`` in seconds, and
    ``step`` is the seconds between ticks. A frame is drawn a step behind the
    frame clock, between the snapshot before the newest and the newest. The
    clock advances by each frame's time and is held between the newest
    snapshot's time and a step after it, so a snapshot that arrives late leaves
    the frames in the wait drawn as the newest holds the world, and the next
    snapshot continues from there with no catching up.

    Each :meth:`advance` sets :attr:`alpha`, from 0 at :attr:`older` to 1 at the
    newest snapshot, and :attr:`changed`. Reads no clock: the
    frame's time is the argument, so a test gives it the arrivals it wants.
    """

    def __init__(self, step: float) -> None:
        if not step > 0.0:
            raise ValueError('the step must be above nought, not %r' % (step,))
        #: Seconds between ticks.
        self.step = float(step)
        #: The snapshot before the newest one frames have read, or None.
        self.older: Any = None
        self._newest: Any = None
        self._clock = 0.0
        #: How far from :attr:`older` (0) to the newest snapshot (1) the last frame is drawn.
        self.alpha = 1.0
        #: Whether the last frame is drawn between :attr:`older` and the newest snapshot; if not
        #: it is drawn as the newest holds the world.
        self.blending = False
        #: Whether the last frame was the first to read a snapshot of a new tick.
        self.changed = False

    def forget(self) -> None:
        """Drop the snapshots read, so the next frame draws the newest as it is."""
        self.older = self._newest = None
        self.blending = False
        self.alpha = 1.0
        self.changed = False

    def advance(self, snapshot: Any, dt: float) -> float:
        """Read ``snapshot`` for a frame ``dt`` seconds long; the frame's :attr:`alpha`.

        A negative ``dt`` adds no time. Until a snapshot of a later time than
        :attr:`older`'s has been read the alpha is 1.
        """
        newest = self._newest
        self.changed = newest is None or int(snapshot.tick) != int(newest.tick)
        if self.changed:
            self.older = newest
        self._newest = snapshot
        now = float(snapshot.time)
        self._clock = min(max(self._clock + max(float(dt), 0.0), now), now + self.step)
        older = self.older
        if older is None or float(older.time) >= now:
            self.blending = False
            self.alpha = 1.0
            return self.alpha
        self.blending = True
        self.alpha = min(max((self._clock - self.step - float(older.time))
                             / (now - float(older.time)), 0.0), 1.0)
        return self.alpha
