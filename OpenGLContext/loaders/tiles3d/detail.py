"""The screen-space error a streamed world is drawn at, held to a frame rate (``--target-fps``).

A tile is drawn where its error in the picture is under the limit, so a larger limit draws fewer triangles.  The governor
here takes the time between frames and moves a factor the limit is multiplied by: up where the frames are slower than
the target asks, down to 1 where they are well under it.  It holds no GL and no clock; the caller says how long each
frame took.
"""
from __future__ import annotations

from collections import deque
from statistics import median

__all__ = ['DetailGovernor']


class DetailGovernor:
    """A factor, from 1 to ``ceiling``, that follows the median of the last ``window`` frame times against ``target`` milliseconds.

    The factor grows by ``growth`` where the median is over the target and shrinks by ``decay`` where it is under
    ``headroom`` of it; it is left where it is in between, and the window is emptied each time it moves, so that the
    frames drawn at the old limit do not move it again.
    """

    def __init__(self, target: float, ceiling: float = 4.0, window: int = 30, growth: float = 1.12,
                 decay: float = 1.05, headroom: float = 0.85) -> None:
        if target <= 0.0:
            raise ValueError('the target frame time is more than 0 milliseconds, not %r' % (target,))
        if ceiling < 1.0 or growth <= 1.0 or decay <= 1.0 or window < 1:
            raise ValueError('a ceiling of at least 1, a window of one frame or more and rates above 1 are needed')
        self.target = float(target)
        self.ceiling = float(ceiling)
        self.growth, self.decay, self.headroom = float(growth), float(decay), float(headroom)
        self.factor = 1.0
        self._times: deque[float] = deque(maxlen=int(window))

    def observe(self, milliseconds: float) -> float:
        """Take the time of one frame; answers the factor to draw the next at."""
        if milliseconds < 0.0:
            return self.factor
        self._times.append(float(milliseconds))
        if len(self._times) < self._times.maxlen:  # type: ignore[operator]  # a deque made with a maximum has one
            return self.factor
        middle = median(self._times)
        if middle > self.target and self.factor < self.ceiling:
            self.factor = min(self.ceiling, self.factor * self.growth)
            self._times.clear()
        elif middle < self.target * self.headroom and self.factor > 1.0:
            self.factor = max(1.0, self.factor / self.decay)
            self._times.clear()
        return self.factor
