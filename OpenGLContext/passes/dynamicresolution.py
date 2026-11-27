"""The render scale that follows the GPU's frame time (``dynamicResolution``).

A frame drawn at ``taau`` costs roughly in proportion to the square of its scale. The controller here
holds a scale among a few steps and moves it when the GPU's milliseconds a frame, read back a frame or
two late (:class:`~OpenGLContext.passes.gputimer.GpuTimer`), say the scale is wrong:

* it goes down after ``drop_after`` readings in a row over the target, to the largest step that
  the reading predicts fits (at least one step, and as many as the overshoot needs);
* it goes up one step after ``raise_after`` readings in a row at which the next step is predicted to
  take under ``headroom`` of the target;
* a reading is left out when it was taken at a scale other than the current one, which is every
  reading that arrives between a step and the first frame drawn at the new scale.

The prediction scales the reading by the ratio of the scales squared. A frame has costs that do not
follow the scene's size, so it over-predicts the climb and under-predicts the fall; the first keeps the
controller from stepping up into a miss and the second is corrected by the next readings.

The controller holds no GL and takes milliseconds from its caller, so a test feeds it a cost model.
"""
from __future__ import annotations

from collections.abc import Sequence

__all__ = ['PRESETS', 'DynamicResolution']

#: The scales it steps among: the performance, balanced and quality presets of ``renderScale``, and
#: two steps between quality and the window's size.
PRESETS: tuple[float, ...] = (0.5, 0.588, 0.667, 0.8, 1.0)


class DynamicResolution:
    """A render scale held among ``presets``, moved by the GPU's frame time.

    ``target`` is the milliseconds a frame is to take; ``ceiling`` and ``floor`` bound the scale. A
    ``ceiling`` that is not a preset is a step of its own. It starts at the ceiling.
    """

    def __init__(self, target: float, ceiling: float = 1.0, floor: float = 0.5,
                 presets: Sequence[float] = PRESETS, drop_after: int = 3, raise_after: int = 30,
                 headroom: float = 0.85) -> None:
        if target <= 0.0:
            raise ValueError('the target frame time is more than 0 milliseconds, not %r' % (target,))
        if ceiling < floor:
            raise ValueError('the ceiling %r is below the floor %r' % (ceiling, floor))
        self.target = float(target)
        self.drop_after = max(1, int(drop_after))
        self.raise_after = max(1, int(raise_after))
        self.headroom = float(headroom)
        self.steps: tuple[float, ...] = tuple(sorted({step for step in presets if floor <= step <= ceiling}
                                                      | {float(ceiling)}))
        self._index = len(self.steps) - 1
        self._over = 0
        self._under = 0
        self._changed = False

    @property
    def scale(self) -> float:
        """The fraction of the window's width and height to draw at."""
        return self.steps[self._index]

    def observe(self, milliseconds: float, scale: float) -> float:
        """Take one reading of the GPU's frame time, drawn at ``scale``; answers the scale to draw at next."""
        if abs(scale - self.scale) > 1e-6 or milliseconds < 0.0:
            return self.scale
        if milliseconds > self.target:
            self._under = 0
            self._over += 1
            if self._over >= self.drop_after:
                self._move(self._fitting(milliseconds))
            return self.scale
        self._over = 0
        if self._index + 1 < len(self.steps) and self._predicted(milliseconds, self._index + 1) <= self.target * self.headroom:
            self._under += 1
            if self._under >= self.raise_after:
                self._move(self._index + 1)
        else:
            self._under = 0
        return self.scale

    def changed(self) -> bool:
        """Whether the scale has moved since this was last asked."""
        found, self._changed = self._changed, False
        return found

    def reset(self, scale: float) -> None:
        """Hold the step nearest ``scale`` and forget the readings in progress."""
        self._index = min(range(len(self.steps)), key=lambda index: abs(self.steps[index] - scale))
        self._over = self._under = 0

    def _predicted(self, milliseconds: float, index: int) -> float:
        """What a frame that took ``milliseconds`` at the current step is predicted to take at step ``index``."""
        return milliseconds * (self.steps[index] / self.scale) ** 2

    def _fitting(self, milliseconds: float) -> int:
        """The largest step below the current one that the reading predicts under the target; the smallest if none."""
        for index in range(self._index - 1, -1, -1):
            if self._predicted(milliseconds, index) <= self.target:
                return index
        return 0

    def _move(self, index: int) -> None:
        index = max(0, min(len(self.steps) - 1, index))
        self._over = self._under = 0
        if index != self._index:
            self._index = index
            self._changed = True
