"""The render scale that follows the GPU's frame time (``quality.adapt``).

A frame drawn at ``taau`` costs roughly in proportion to the square of its scale. The controller here
holds a scale among a few steps and moves it when the GPU's milliseconds a frame, read back a frame or
two late (:class:`~OpenGLContext.passes.gputimer.GpuTimer`), say the scale is wrong:

* it goes down after ``drop_after`` readings in a row over the target, to the largest step that
  the reading predicts fits (at least one step, and as many as the overshoot needs);
* it goes up one step after ``raise_after`` readings in a row at which the next step is predicted to
  take under ``headroom`` of the target;
* a climb that is taken back within :data:`SURVIVE` times ``raise_after`` readings doubles the readings the next climb
  waits for, up to :data:`MOST_PATIENCE` times as long, and a climb that lasts longer ends the waiting; a scene on which
  a step costs more than the prediction says is climbed into less and less often, where each climb would be a resolution
  change, a temporal history dropped and a frame to build the new targets;
* a reading is left out when it was taken at a scale other than the current one, which is every
  reading that arrives between a step and the first frame drawn at the new scale.

The prediction scales the reading by the ratio of the scales squared. A frame has costs that do not
follow the scene's size, so it over-predicts the climb and under-predicts the fall; the first keeps the
controller from stepping up into a miss and the second is corrected by the next readings.

The controller holds no GL and takes milliseconds from its caller, so a test feeds it a cost model.

:class:`FrameTimeSteps` is the counting of readings on its own, which
:class:`~OpenGLContext.passes.qualityladder.QualityLadder` moves the quality settings by.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Optional

__all__ = ['MOST_PATIENCE', 'PRESETS', 'SURVIVE', 'DynamicResolution', 'FrameTimeSteps']

#: How many times ``raise_after`` readings a climb must last to end the waiting its being taken back started.
SURVIVE = 4
#: How many times ``raise_after`` readings a climb waits for at most, after climbs that were taken back.
MOST_PATIENCE = 32

#: The scales it steps among: the performance, balanced and quality presets of ``quality.renderScale``, two
#: steps between quality and the window's size, and two below the performance preset for a GPU that
#: cannot hold the target at half size.
PRESETS: tuple[float, ...] = (0.25, 0.35, 0.5, 0.588, 0.667, 0.8, 1.0)


class FrameTimeSteps:
    """A setting held on one of ``count`` steps, step 0 the cheapest, moved by the GPU's frame time.

    ``target`` is the milliseconds a frame is to take.  It starts on the dearest step.  A subclass says what
    a frame is predicted to take on another step (:meth:`_predicted`).
    """

    def __init__(self, target: float, count: int, drop_after: int, raise_after: int, headroom: float) -> None:
        if target <= 0.0:
            raise ValueError('the target frame time is more than 0 milliseconds, not %r' % (target,))
        self.target = float(target)
        self.drop_after = max(1, int(drop_after))
        self.raise_after = max(1, int(raise_after))
        self.headroom = float(headroom)
        self._count = count
        self._index = count - 1
        self._over = 0
        self._under = 0
        self._changed = False
        self._patience = 1
        #: The readings since the last climb while it may still be taken back, None otherwise.
        self._since_climb: Optional[int] = None

    @property
    def at_top(self) -> bool:
        """Whether it is on the dearest step."""
        return self._index == self._count - 1

    @property
    def at_bottom(self) -> bool:
        """Whether it is on the cheapest step."""
        return self._index == 0

    def take(self, milliseconds: float) -> None:
        """Count one reading of a frame drawn on the current step, and move where the count says to."""
        if self._since_climb is not None:
            self._since_climb += 1
            if self._since_climb > self.raise_after * SURVIVE:
                self._since_climb, self._patience = None, 1
        if milliseconds > self.target:
            self._under = 0
            self._over += 1
            if self._over >= self.drop_after:
                self._move(self._fitting(milliseconds))
            return
        self._over = 0
        if not self.at_top and self._predicted(milliseconds, self._index + 1) <= self.target * self.headroom:
            self._under += 1
            if self._under >= self._readings_to_climb():
                self._move(self._index + 1)
        else:
            self._under = 0

    def forget(self) -> None:
        """Start the counts of readings in a row again."""
        self._over = self._under = 0

    def restart(self) -> None:
        """Forget the readings in a row and the climb that may be taken back."""
        self.forget()
        self._since_climb = None

    def changed(self) -> bool:
        """Whether the step has moved since this was last asked."""
        found, self._changed = self._changed, False
        return found

    def _readings_to_climb(self) -> int:
        """The readings in a row with room for the next step up that it takes to go there."""
        return self.raise_after * self._patience

    def _predicted(self, milliseconds: float, index: int) -> float:
        """What a frame that took ``milliseconds`` on the current step is predicted to take on step ``index``."""
        raise NotImplementedError

    def _fitting(self, milliseconds: float) -> int:
        """The dearest step below the current one that the reading predicts under the target; the cheapest if none."""
        for index in range(self._index - 1, -1, -1):
            if self._predicted(milliseconds, index) <= self.target:
                return index
        return 0

    def _move(self, index: int) -> None:
        index = max(0, min(self._count - 1, index))
        self.forget()
        if index != self._index:
            if index > self._index:
                self._since_climb = 0
            else:
                if self._since_climb is not None:
                    self._patience = min(self._patience * 2, MOST_PATIENCE)
                self._since_climb = None
            self._index = index
            self._changed = True


class DynamicResolution(FrameTimeSteps):
    """A render scale held among ``presets``, moved by the GPU's frame time.

    ``target`` is the milliseconds a frame is to take; ``ceiling`` and ``floor`` bound the scale. A
    ``ceiling`` that is not a preset is a step of its own. It starts at the ceiling.
    """

    def __init__(self, target: float, ceiling: float = 1.0, floor: float = 0.5,
                 presets: Sequence[float] = PRESETS, drop_after: int = 3, raise_after: int = 30,
                 headroom: float = 0.85) -> None:
        if ceiling < floor:
            raise ValueError('the ceiling %r is below the floor %r' % (ceiling, floor))
        self.steps: tuple[float, ...] = tuple(sorted({step for step in presets if floor <= step <= ceiling}
                                                      | {float(ceiling)}))
        super().__init__(target, len(self.steps), drop_after, raise_after, headroom)

    @property
    def scale(self) -> float:
        """The fraction of the window's width and height to draw at."""
        return self.steps[self._index]

    def observe(self, milliseconds: float, scale: float) -> float:
        """Take one reading of the GPU's frame time, drawn at ``scale``; answers the scale to draw at next."""
        if abs(scale - self.scale) <= 1e-6 and milliseconds >= 0.0:
            self.take(milliseconds)
        return self.scale

    def reset(self, scale: float) -> None:
        """Hold the step nearest ``scale`` and forget the readings in progress."""
        self._index = min(range(len(self.steps)), key=lambda index: abs(self.steps[index] - scale))
        self.restart()

    def _predicted(self, milliseconds: float, index: int) -> float:
        """What a frame that took ``milliseconds`` at the current scale is predicted to take at step ``index``'s."""
        return milliseconds * (self.steps[index] / self.scale) ** 2
